import os
import json
import gradio as gr
from google import genai
from google.genai import types
from datetime import datetime

# 設定紀錄存檔路徑
HISTORY_FILE = "ai_analyze_history.json"


# --- 歷史紀錄管理邏輯 ---
def load_history():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return []
    return []


def save_history(history):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


# 自定義 CSS
custom_css = """
.result-text { font-size: 1.3rem !important; line-height: 1.6 !important; }
"""


def process_and_ask(api_key, sys_prompt, instruction, file_objs, project_path, selected_model, mode, temperature, history):
    final_api_key = api_key if api_key else os.environ.get("GEMINI_API_KEY")
    if not final_api_key:
        return "❌ 錯誤：請輸入 API Token。", "Key Missing", history, gr.update(), ""

    client = genai.Client(api_key=final_api_key)
    model_id = selected_model

    # 判斷是否支援思考模式
    is_thinking_model = "thinking" in selected_model.lower() or "pro-preview" in selected_model.lower()

    # 組合內容
    combined_content = f"系統角色設定：{sys_prompt}\n\n指令：{instruction}\n\n"

    # 讀取本地專案
    if project_path and os.path.isdir(project_path):
        combined_content += f"--- 專案目錄結構 ---\n(路徑: {project_path})\n"
        if mode == "完整分析 (讀取檔案內容)":
            for root, dirs, files in os.walk(project_path):
                dirs[:] = [d for d in dirs if d not in ['.git', 'node_modules', 'dist']]
                for file in files:
                    if file.endswith(('.ts', '.js', '.py', '.txt', '.log', '.json', '.css', '.scss', '.yaml', '.yml',
                                      'Dockerfile')):
                        try:
                            with open(os.path.join(root, file), 'r', encoding='utf-8') as f:
                                combined_content += f"\n[File: {file}]\n{f.read()}\n"
                        except:
                            pass

    # 讀取手動上傳檔案
    if file_objs:
        for f_obj in file_objs:
            try:
                # Gradio 的 file 對象直接用 .name 即可取得暫存路徑，不需要 join(root)
                with open(f_obj.name, 'r', encoding='utf-8', errors='ignore') as f:
                    combined_content += f"\n[Uploaded File: {os.path.basename(f_obj.name)}]\n{f.read()}\n"
            except Exception as e:
                combined_content += f"\n[Error reading {os.path.basename(f_obj.name)}: {str(e)}]\n"
    try:
        response = client.models.generate_content(
            model=model_id,
            contents=combined_content,
            config=types.GenerateContentConfig(
                thinking_config={'include_thoughts': True} if is_thinking_model else None,
                temperature=temperature,
            )
        )

        usage = response.usage_metadata
        res_text = response.text
        # --- 精確計算邏輯 ---
        prompt_tokens = usage.prompt_token_count
        candidate_tokens = usage.candidates_token_count
        total_tokens = usage.total_token_count

        # 計算隱藏推理 Token (總計 - 提問 - 回答)
        # 注意：在某些情況下，這部分也可能被包含在 candidate_tokens 內，
        # 但透過 total 的差值計算是最準確的「額度消耗」觀察法。
        reasoning_tokens = total_tokens - (prompt_tokens + candidate_tokens)
        if reasoning_tokens < 0: reasoning_tokens = 0  # 避免極端情況下的負值

        stats = (
            f"📊 模型: {model_id}\n"
            f"📥 提問 (Input): {prompt_tokens}\n"
            f"📤 回答 (Output): {candidate_tokens}\n"
            f"🧠 推理 (Hidden): {reasoning_tokens}\n"
            f"-------------------\n"
            f"💰 總計消耗: {total_tokens}"
        )

        # 建立歷史紀錄
        new_entry = {
            "id": datetime.now().strftime("%Y%m%d_%H%M%S"),
            "title": f"[{datetime.now().strftime('%H:%M')}] {instruction[:12]}...",
            "prompt": instruction,
            "answer": res_text,
            "stats": stats,
            "path": project_path
        }
        history.insert(0, new_entry)
        save_history(history)

        # 生成給筆記區的「自動待辦建議」 (簡單提取)
        note_suggestion = f"💡 建議行動項目 ({datetime.now().strftime('%m/%d')}):\n"
        if "error" in res_text.lower() or "fix" in res_text.lower():
            note_suggestion += "- [ ] 修正分析中提到的 Bug\n"
        note_suggestion += "- [ ] 備份相關受影響檔案\n"

        titles = [item["title"] for item in history]
        return res_text, stats, history, gr.update(choices=titles, value=titles[0]), note_suggestion

    except Exception as e:
        return f"❌ 錯誤: {str(e)}", "Error", history, gr.update(), ""


# 點擊歷史紀錄載入
def load_selected(title, history):
    for item in history:
        if item["title"] == title:
            return item["answer"], item["stats"], item["prompt"], item.get("path", "")
    return "", "", "", ""


# 個別刪除歷史
def delete_single_history(selected_title, history):
    if not selected_title:
        return history, gr.update(), "", "", "", ""
    
    new_history = [item for item in history if item["title"] != selected_title]
    save_history(new_history)
    titles = [item["title"] for item in new_history]
    
    return new_history, gr.update(choices=titles, value=None), "", "", "", ""


# 清除歷史
def clear_all_history():
    save_history([])
    return "", "已清空", [], gr.update(choices=[], value=None), ""


with gr.Blocks(theme=gr.themes.Soft(), title="AI Analyze Pro", css=custom_css) as demo:
    history_state = gr.State(load_history())

    gr.Markdown("# 🚀 專案全方位分析儀")

    with gr.Row():
        # --- 左側：核心控制區 (scale=1) ---
        with gr.Column(scale=1, elem_classes=["sidebar-box"]):
            gr.Markdown("### 📜 歷史分析紀錄")
            history_list = gr.Radio(
                choices=[item["title"] for item in load_history()],
                label="選取舊紀錄",
                value=None
            )
            with gr.Row():
                delete_single_btn = gr.Button("🗑️ 刪除選定", size="sm")
                delete_btn = gr.Button("🗑️ 清空紀錄", variant="stop", size="sm")
            gr.Markdown("---")

            # 配置區
            api_key_input = gr.Textbox(label="🔑 API Token", type="password")
            sys_prompt_input = gr.Textbox(label="🎭 系統角色定義", value="專業工程師與 AMR 專家", lines=2)
            path_input = gr.Textbox(label="📂 本地專案路徑", placeholder="/home/farobot/...")
            mode_radio = gr.Radio(["僅目錄樹", "完整分析"], label="分析深度", value="僅目錄樹")

            # --- 移動至此：模型選擇與開始按鈕 ---
            gr.Markdown("---")
            with gr.Group():
                model_dropdown = gr.Dropdown(
                    choices=[
                        "gemini-3-flash-preview", 
                        "gemini-3.1-pro-preview", 
                        "gemini-2.5-flash", 
                        "gemini-2.5-pro", 
                        "gemini-2.0-flash", 
                        "gemini-2.0-flash-thinking-exp",
                        "gemini-2.0-pro-exp"
                    ],
                    label="🧠 模型選擇",
                    value="gemini-3-flash-preview"
                )
                temp_slider = gr.Slider(0, 1, 0.3, label="創意度 (低=精確)")
                submit_btn = gr.Button("🚀 開始分析", variant="primary", size="lg")

        # --- 中間：指令與回覆區 (scale=2) ---
        with gr.Column(scale=2):
            prompt_input = gr.Textbox(
                label="💬 具體診斷指令",
                placeholder="例如：分析這個專案的狀態並找出潛在 Bug...",
                lines=10,
                elem_classes=["main-input"]
            )
            output_md = gr.Markdown(label="AI 分析結果", elem_classes=["result-text"])

        # --- 右側：監控與筆記 (scale=1) ---
        with gr.Column(scale=1):
            usage_txt = gr.Textbox(label="📊 資源消耗", interactive=False)
            file_input = gr.File(label="手動補充檔案", file_count="multiple")
            note_area = gr.Textbox(label="📝 待辦清單 / 筆記", lines=15)

    # 事件連動
    submit_btn.click(
        fn=process_and_ask,
        inputs=[api_key_input, sys_prompt_input, prompt_input, file_input, path_input, model_dropdown, mode_radio,
                temp_slider, history_state],
        outputs=[output_md, usage_txt, history_state, history_list, note_area]
    )

    history_list.change(
        fn=load_selected,
        inputs=[history_list, history_state],
        outputs=[output_md, usage_txt, prompt_input, path_input]
    )

    delete_single_btn.click(
        fn=delete_single_history,
        inputs=[history_list, history_state],
        outputs=[history_state, history_list, output_md, usage_txt, prompt_input, path_input]
    )

    delete_btn.click(fn=clear_all_history, outputs=[output_md, usage_txt, history_state, history_list, note_area])

if __name__ == "__main__":
    demo.launch(server_name="0.0.0.0", server_port=7860)
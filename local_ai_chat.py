import os
import json
import gradio as gr
import ollama
import fitz
from docx import Document
from datetime import datetime

# --- 1. 歷史紀錄存取 ---
HISTORY_FILE = "local_ai_history.json"


def load_history():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except:
            return []
    return []


def save_history(history):
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


# --- 2. 檔案讀取 (加入錯誤處理) ---
def extract_text(file_path):
    ext = os.path.splitext(file_path)[1].lower()
    try:
        if ext == '.pdf':
            with fitz.open(file_path) as doc:
                return "".join([p.get_text() for p in doc])
        elif ext == '.docx':
            doc = Document(file_path)
            return "\n".join([p.text for p in doc.paragraphs])
        else:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                return f.read()
    except Exception as e:
        return f"[讀取失敗: {str(e)}]"


# --- 3. 核心對話處理 (Gradio 6 專屬 Dictionary 格式) ---
def bot_response(user_input, chat_history, sys_prompt, files, project_path, model, mode, temp, raw_history):
    if not user_input and not files:
        return "", chat_history, "`請輸入指令或上傳檔案`", raw_history, gr.update()

    context = ""
    is_analysis = user_input.startswith("🔍 [系統指令: 啟動專案分析]")

    # 專案分析模式：針對 T600 (4GB) 顯存進行讀取截斷
    if is_analysis:
        context = "【系統執行：Farobot 專案深度診斷】\n"
        if project_path and os.path.isdir(project_path):
            for root, _, fs in os.walk(project_path):
                if any(x in root for x in ['.git', 'node_modules', '__pycache__']): continue
                for f in fs:
                    if f.endswith(('.py', '.ts', '.js', '.json', '.yaml', 'Dockerfile')):
                        text = extract_text(os.path.join(root, f))
                        context += f"\n檔案: {f}\n內容: {text[:800]}\n"  # 限制字數防 OOM
        user_input = "請根據上述檔案，分析專案架構並指出潛在的 Bug 或優化點。"

    if files:
        for f in files:
            context += f"\n附件: {os.path.basename(f.name)}\n內容: {extract_text(f.name)[:1000]}\n"

    display_user_msg = "🚀 啟動專案深度分析" if is_analysis else user_input

    try:
        # 呼叫 Ollama 推理
        response = ollama.generate(
            model=model,
            prompt=context + user_input,
            system=sys_prompt,
            options={
                'temperature': temp,
                'num_ctx': 4096  # 🛡️ 關鍵救星：強制限制上下文長度為 4K tokens，保住你的 4GB 顯存！
            }
        )
        answer = response['response']
        stats = f"⚡ 模型: {model} | ⏱️ 耗時: {response.get('total_duration', 0) / 1e9:.2f}s"

        # --- 確保維持 Gradio 6 要求的字典格式 ---
        chat_history.append({"role": "user", "content": display_user_msg})
        chat_history.append({"role": "assistant", "content": answer})

        # 歷史存檔邏輯
        new_entry = {
            "title": f"[{datetime.now().strftime('%H:%M')}] {display_user_msg[:12]}",
            "chat": chat_history,
            "stats": stats
        }
        raw_history.insert(0, new_entry)
        save_history(raw_history)

        return "", chat_history, stats, raw_history, gr.update(choices=[i["title"] for i in raw_history],
                                                               value=new_entry["title"])
    except Exception as e:
        chat_history.append({"role": "user", "content": display_user_msg})
        chat_history.append({"role": "assistant", "content": f"❌ 系統錯誤: {str(e)}"})
        return "", chat_history, "Error", raw_history, gr.update()


# --- 4. UI 輔助功能 ---
def load_record(title, history):
    for i in history:
        if i["title"] == title: return i["chat"], i["stats"]
    return [], "`新對話開始`"


def delete_record(title, history):
    new_h = [i for i in history if i["title"] != title]
    save_history(new_h)
    return gr.update(choices=[i["title"] for i in new_h], value=None), [], "`✅ 紀錄已移除`", new_h


# --- 5. 介面佈局 ---
with gr.Blocks(title="AI 診斷工作站",theme=gr.themes.Soft(primary_hue="indigo", secondary_hue="slate"),
               css=".container { max-width: 1400px; margin: auto; }") as demo:
    raw_history_state = gr.State(load_history())

    with gr.Row(elem_classes=["container"]):
        # --- 左側：控制面板 ---
        with gr.Column(scale=3, variant="panel"):
            gr.Markdown("### ⚙️ 模型與環境")
            model_drop = gr.Dropdown(
                choices=["llama3.2", "nemotron-mini", "llama3.1", "qwen2.5-coder"],
                label="本地模型選擇", value="llama3.2"
            )
            temp_sld = gr.Slider(0, 1, 0.3, label="創意度 (Temperature)")
            sys_msg = gr.Textbox(value="你是一位專業的 AMR 機器人工程師，請用繁體中文簡潔回答。", label="系統提示詞",
                                 lines=2)

            gr.Markdown("---")
            gr.Markdown("### 📂 分析目標")
            path_txt = gr.Textbox(label="專案絕對路徑", placeholder="/home/farobot/...")
            mode_rd = gr.Radio(["僅目錄樹", "完整分析"], label="掃描模式", value="僅目錄樹")
            file_up = gr.File(label="補充文件", file_count="multiple")

            gr.Markdown("---")
            gr.Markdown("### 📜 歷史對話")
            hist_drop = gr.Dropdown(choices=[i["title"] for i in load_history()], label="讀取舊紀錄")
            # 刪除按鈕精確放置於下拉選單下方
            del_btn = gr.Button("🗑️ 刪除選定紀錄", variant="stop")

        # --- 右側：聊天主視窗 ---
        with gr.Column(scale=7):
            gr.Markdown("## 💬 AI 診斷工作站")

            # 🛑 最核心的一步：直接拿掉 type="messages"，因為 Gradio 6 預設並強制使用該格式
            chatbot = gr.Chatbot(label="對話內容", height=650)

            with gr.Row():
                msg_input = gr.Textbox(placeholder="輸入對話訊息或問題...", scale=8, show_label=False)
                send_btn = gr.Button("發送", scale=1, variant="primary")

            with gr.Row():
                analyze_btn = gr.Button("🔍 啟動專案深度分析", variant="secondary")
                clear_chat = gr.Button("🧹 清空對話畫面", variant="secondary")

            status_md = gr.Markdown("`目前狀態: 準備就緒 | GPU (T600) 加速中`")

    # --- 6. 事件觸發綁定 ---
    msg_input.submit(bot_response,
                     [msg_input, chatbot, sys_msg, file_up, path_txt, model_drop, mode_rd, temp_sld, raw_history_state],
                     [msg_input, chatbot, status_md, raw_history_state, hist_drop])
    send_btn.click(bot_response,
                   [msg_input, chatbot, sys_msg, file_up, path_txt, model_drop, mode_rd, temp_sld, raw_history_state],
                   [msg_input, chatbot, status_md, raw_history_state, hist_drop])

    analyze_btn.click(lambda: "🔍 [系統指令: 啟動專案分析]", None, msg_input).then(
        bot_response,
        [msg_input, chatbot, sys_msg, file_up, path_txt, model_drop, mode_rd, temp_sld, raw_history_state],
        [msg_input, chatbot, status_md, raw_history_state, hist_drop]
    )

    hist_drop.change(load_record, [hist_drop, raw_history_state], [chatbot, status_md])
    del_btn.click(delete_record, [hist_drop, raw_history_state], [hist_drop, chatbot, status_md, raw_history_state])
    clear_chat.click(lambda: [], None, chatbot)

if __name__ == "__main__":
    demo.launch(server_name="0.0.0.0", server_port=7860)
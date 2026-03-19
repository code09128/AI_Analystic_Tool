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
# --- 3. 核心對話處理 (Gradio 6 專屬 Dictionary 格式) ---
def bot_response(user_input, chat_history, sys_prompt, files, project_path, model, mode, temp, raw_history):
    if not user_input and not files and not user_input.startswith("🔍"):
        return "", chat_history, "`請輸入指令或上傳檔案`", raw_history, gr.update()

    context = ""
    is_analysis = user_input.startswith("🔍 [系統指令: 啟動專案分析]")

    # 🚀 新增防呆 1：自動清除路徑頭尾的空白、引號與換行符號
    clean_path = project_path.strip(' "\'\t\n') if project_path else ""

    # --- 專案分析模式 ---
    if is_analysis:
        display_user_msg = f"🚀 啟動專案深度分析 ({mode})"

        # 🛑 新增防呆 2：嚴格檢查路徑到底存不存在！如果不存在，直接報錯攔截！
        if not clean_path or not os.path.isdir(clean_path):
            error_msg = f"❌ 系統攔截：找不到資料夾路徑 `{clean_path}`！\n請檢查路徑是否拼錯，或是確認是否有雙層資料夾 (例如：`E:\\python\\python_ai_tool\\python_ai_tool`)。"
            chat_history.append({"role": "user", "content": display_user_msg})
            chat_history.append({"role": "assistant", "content": error_msg})
            return "", chat_history, "路徑錯誤", raw_history, gr.update()

        # 路徑正確，開始讀取專案
        context = f"【系統執行：專案深度診斷 - 模式：{mode}】\n\n"
        tree_str = "📂 專案目錄結構：\n"
        file_contents = "\n📝 檔案內容擷取：\n"
        total_chars = 0
        char_limit = 12000  # 總字數安全上限，防 OOM

        for root, dirs, fs in os.walk(clean_path):
            # 排除不必要的環境與編譯資料夾
            dirs[:] = [d for d in dirs if
                       not d.startswith('.') and d not in ['node_modules', '__pycache__', 'venv', 'env']]

            level = root.replace(clean_path, '').count(os.sep)
            indent = ' ' * 4 * level
            folder_name = os.path.basename(root) if level > 0 else os.path.basename(clean_path)
            tree_str += f"{indent}📁 {folder_name}/\n"

            sub_indent = ' ' * 4 * (level + 1)
            for f in fs:
                if f.endswith(('.py', '.ts', '.js', '.json', '.yaml', '.yml', 'Dockerfile', '.md', '.txt')):
                    tree_str += f"{sub_indent}📄 {f}\n"

                    # 完整分析模式才讀取內容
                    if mode == "完整分析" and total_chars < char_limit:
                        file_path = os.path.join(root, f)
                        text = extract_text(file_path)
                        snippet = text[:1000]
                        file_contents += f"\n--- 檔案：{f} ---\n{snippet}\n"
                        total_chars += len(snippet)

        if mode == "僅目錄樹":
            context += tree_str
            user_input = "請根據上述的「專案目錄結構」，分析此專案的系統架構設計，並推測各資料夾與核心檔案的負責功能。"
        else:
            context += tree_str + file_contents
            user_input = "請綜合上述的「目錄結構」與「檔案內容」，深入分析專案運作邏輯，並指出潛在的 Bug 或優化點。"

        if len(context) > 15000:
            context = context[:15000] + "\n\n...[因硬體記憶體限制，部分內容已截斷]...\n"

    if files:
        for f in files:
            context += f"\n附件: {os.path.basename(f.name)}\n內容: {extract_text(f.name)[:1500]}\n"

    # 確保顯示訊息正確
    if not is_analysis:
        display_user_msg = user_input

    try:
        # 呼叫 Ollama 推理
        response = ollama.generate(
            model=model,
            prompt=context + "\n\n" + user_input,
            system=sys_prompt,
            options={
                'temperature': temp,
                'num_ctx': 4096
            }
        )
        answer = response['response']
        stats = f"⚡ 模型: {model} | ⏱️ 耗時: {response.get('total_duration', 0) / 1e9:.2f}s"

        chat_history.append({"role": "user", "content": display_user_msg})
        chat_history.append({"role": "assistant", "content": answer})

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

            status_md = gr.Markdown("`目前狀態: ")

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
    demo.launch(server_name="localhost", server_port=7860)
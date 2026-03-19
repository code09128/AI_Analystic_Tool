import os
import sys
from google import genai
from google.genai import types

# 從系統環境變數中取得 GEMINI_API_KEY 作為驗證金鑰
API_KEY = os.environ.get("GEMINI_API_KEY")

# 初始化 GenAI 客戶端實例
client = genai.Client(api_key=API_KEY)

def ai_developer(instruction, use_pro=True):
    """
    呼叫 Gemini 模型以生成 AI 回覆。
    
    參數:
        instruction (str): 要傳送給 AI 的提示指令。
        use_pro (bool): 是否使用 Pro 模型。預設為 True。
    """
    # 依據參數決定要使用的模型版本
    model_id = "gemini-3.1-pro-preview" if use_pro else "gemini-3-flash-preview"

    print(f"🚀 使用 {model_id} 處理中...")

    try:
        # 向指定的模型發送生成內容請求
        response = client.models.generate_content(
            model=model_id,
            contents=instruction,
            config=types.GenerateContentConfig(
                # 若為 Pro 模型則啟用思考過程 (Thinking Config)，Flash 模型則停用以節省資源
                thinking_config={'include_thoughts': True} if use_pro else None,
                # 設定生成結果的隨機性，數值越高越具創造力
                temperature=0.7,
            )
        )

        # 輸出 AI 產生的文字結果
        print("\n--- AI 回覆 ---")
        print(response.text)

        # 擷取並顯示本次請求的 Token 使用量統計資訊
        usage = response.usage_metadata
        print("\n" + "=" * 30)
        print(f"📊 {model_id} Token 統計:")
        print(f"  - 提問 (Prompt): {usage.prompt_token_count}")
        print(f"  - 回答 (Candidates): {usage.candidates_token_count}")
        print(f"  - 總計 (Total): {usage.total_token_count}")
        print("=" * 30)

    except Exception as e:
        # 捕捉例外錯誤，特別處理 HTTP 429 資源耗盡 (Rate Limit/Quota) 錯誤
        if "429" in str(e):
            print("\n❌ 額度爆了！(429 Resource Exhausted)")
            if use_pro:
                print("💡 建議：Pro 版每天額度很少，請改用不帶參數的 Flash 版試試：")
                print(f"   指令：python3 {sys.argv[0]} '{instruction}'")
            else:
                print("💡 提示：Flash 版也暫時滿載，請等 30 秒後再試。")
        else:
            # 處理其他未預期的錯誤
            print(f"❌ 發生錯誤: {e}")

if __name__ == "__main__":
    # 檢查命令列參數，至少需要提供一個指令參數
    if len(sys.argv) > 1:
        # 判斷使用者是否在命令列中指定了 '--pro' 參數
        is_pro = "--pro" in sys.argv
        # 執行主要功能函式
        ai_developer(sys.argv[1], use_pro=is_pro)
    else:
        # 若未提供參數，則印出使用說明
        print("用法: python3 python_ai.py '你的指令' [--pro]")

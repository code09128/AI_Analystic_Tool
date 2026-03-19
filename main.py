from google import genai

if __name__ == '__main__':
    # 初始化 Google GenAI 客戶端，並提供 API 金鑰
    # 注意：在正式環境中，建議將 API 金鑰儲存於環境變數中以確保安全
    client = genai.Client(api_key="AIzaSyB0kwLeItvQGc3KgpI3piLepmomYYOsdsg")

    # 取得並迭代 GenAI 服務中所有可用的模型列表
    # 印出每個模型的名稱與支援的功能，以確認可使用的資源
    for m in client.models.list():
        print(f"模型名稱: {m.name}, 支援功能: {m.supported_methods}")

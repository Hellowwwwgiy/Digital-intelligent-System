"""实验 1-3：RAG 问答生成（检索 -> 组装 prompt -> 生成带引用的答案）。

LLM 配置（OpenAI 兼容接口，三个变量缺一不可）：
    $env:RAG_LLM_BASE_URL = "https://api.openai.com/v1"
    $env:RAG_LLM_API_KEY  = "sk-..."
    $env:RAG_LLM_MODEL    = "gpt-4o-mini"
未配置时自动回退到离线模板生成，保证实验流程可完整跑通。
"""

from rag_lib import (
    LLM_API_KEY,
    LLM_BASE_URL,
    LLM_MODEL,
    MAX_DISTANCE,
    TOP_K,
    build_knowledge_base,
    generate_answer,
    llm_configured,
    mask_key,
    open_client,
    retrieve,
    step,
    title,
)

QUESTIONS = [
    "Which parameters control HNSW index quality and how do they affect recall?",
    "What are the requirements for embedded deployment?",
    "Why does hybrid search help with rare error codes?",
    "What is the best recipe for pasta carbonara?",
]


def main() -> None:
    client = open_client()
    collection = build_knowledge_base(client)

    title("实验 1 / RAG 问答生成")
    if llm_configured():
        print(f"生成后端     : LLM {LLM_MODEL} @ {LLM_BASE_URL}（key={mask_key(LLM_API_KEY)}，来自 .env）")
    else:
        print("生成后端     : 离线模板生成（工程根目录 .env 缺少 DEEPSEEK_API_KEY）")
    print(f"检索参数     : Top-{TOP_K}, 距离阈值 {MAX_DISTANCE}")

    answered = 0
    correct = 0
    backends: set[str] = set()
    # 关键词校验：答案中是否出现该问题的核心概念（拒答也记为正确）
    expectations = [
        ["ef_search", "ef_construction"],
        ["ascii", "embedded"],
        ["keyword", "exact", "identifier"],
    ]
    for index, question in enumerate(QUESTIONS, start=1):
        step(f"问题 {index}：{question}")
        hits = retrieve(collection, question, k=TOP_K)
        kept = [hit for hit in hits if hit["distance"] <= MAX_DISTANCE]

        print("检索到的上下文：")
        for hit in hits:
            flag = "使用" if hit["distance"] <= MAX_DISTANCE else "丢弃(超阈值)"
            print(f"  [{flag}] {hit['id']} 距离={hit['distance']:.4f} 来源={hit['doc_title']}")
        if not kept:
            print("\n生成结果：知识库未覆盖该问题，直接拒答，不调用大模型。")
            print("回答：The knowledge base does not cover this question.")
            correct += 1
            continue

        answer, backend, prompt_preview = generate_answer(question, kept)
        answered += 1
        backends.add(backend)
        if any(word in answer.lower() for word in expectations[index - 1]):
            correct += 1
        print("\nprompt 预览（前 320 字符）：")
        print("  " + prompt_preview[:320].replace("\n", "\n  "))
        print(f"\n生成方式：{backend}")
        print("回答：")
        for line in answer.splitlines():
            print(f"  {line}")

    title("实验 1 / 小结")
    print(f"问题总数     : {len(QUESTIONS)}")
    print(f"已生成回答   : {answered}")
    print(f"拒答（超阈值）: {len(QUESTIONS) - answered}")
    print(f"[SUMMARY] 答案准确率 {correct}/{len(QUESTIONS)}（关键词校验，拒答计为正确）| "
          f"生成后端 {', '.join(sorted(backends)) if backends else '无'} | "
          f"拒答 {len(QUESTIONS) - answered}/{len(QUESTIONS)}（无关问题，阈值拦截）")
    if not llm_configured():
        print("\n提示：在工程根目录 .env 中写入 DEEPSEEK_API_KEY 即可切换到真实大模型生成：")
        print("  DEEPSEEK_API_KEY=sk-...")
        print("  RAG_LLM_BASE_URL=https://api.deepseek.com/v1")
        print("  RAG_LLM_MODEL=deepseek-chat")

    client.close()


if __name__ == "__main__":
    main()

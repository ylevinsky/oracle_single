# Довідник сховища RAG

[Посібник із відтворення](postgres-common-recipe.md) | [Каталог інструментів](postgres-common-tools.md)

## rag_hybrid

Діючі інструменти RAG працюють із наведеними нижче схемами. Якщо назва мітки AGE містить великі й малі літери, беріть її в подвійні лапки.

| Схема | Призначення |
|---|---|
| [public](postgres-common-relations/public.md) | Вихідні документи, фрагменти для пошуку, кеш запитань і докази для тверджень графа. |
| [rag_knowledge_graph](postgres-common-relations/rag_knowledge_graph.md) | Перехід між документами, фрагментами та сутностями за зв’язками графа. |
| [session_graph](postgres-common-relations/session_graph.md) | Графова проєкція історії сеансів. |
| [session_memory](postgres-common-relations/session_memory.md) | Історія сеансів, розгляд збоїв і подання для контролю строків зберігання. |

## rag

[Опис попереднього корпусу](postgres-common-rag-rollback.md) охоплює таблиці `documents`, `chunks` і `qa_cache`. Сервер не використовує `rag` як робочу локальну базу.

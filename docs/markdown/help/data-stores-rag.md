
---
title: Data stores & RAG
summary: Upload your documents, index them, and mount a datastore in a chat to answer from your own sources.
group: features
order: 1
audience: intermediate
icon: database
aliases: rag, datastore, knowledge base, level_2_intermediate, intermediate
---
# Data stores & RAG

**RAG** (Retrieval-Augmented Generation) lets the AI answer from *your* documents instead of its training data. LoLLMs stores documents in **datastores** (SafeStore databases), indexes them with a vectorizer, and retrieves the best-matching passages for each question.

## Create and fill a datastore

1. Open **Data Studio** from the sidebar (database icon).
2. Click **New datastore**, name it and confirm.
3. Add content by **uploading files** (PDF, DOCX, TXT, Markdown, HTML, CSV, code…), **importing from a URL**, or **importing artefacts** from your conversations.
4. LoLLMs chunks and vectorizes the content. Progress and per-file status are shown in the datastore view.
5. Use the **graph manager** to inspect how chunks relate to each other, and to delete noisy sources.

> Indexing uses the **RAG binding** configured for your account (Settings → RAG). If indexing fails, check that a vectorizer is selected there.

## Use a datastore in a chat

Mounting attaches a datastore to a conversation:

1. Open the **Data zone** panel in a discussion.
2. Pick the datastore(s) to mount.
3. Ask your question. The matching passages are inserted into the prompt automatically.

You can tune **how many chunks** to retrieve and the **similarity threshold** in the data zone. The **Context explorer** shows exactly which passages were injected — see **[The chat](/help?topic=the-chat)**.

### RAG settings worth knowing

- **`chunk_size` / `chunk_overlap` are counted in tokens** for every strategy except one (which counts characters). A tokenizer is always resolved (vectorizer-native → custom → tiktoken), so a numeric value behaves consistently across strategies.
- **`markdown` strategy** emits one chunk per heading section and never merges small sections — heading-heavy documents therefore produce chunks smaller than `chunk_size` regardless of the setting.
- Changing a datastore's chunk settings requires the running index to be **evicted** so the new configuration is picked up.

## Sharing datastores

Datastores are private to your account by default. A **Share** dialog lets you grant another user access to a datastore so they can mount and query the same documents.

## Practical tips

- Prefer **clean, well-titled documents**; chunk boundaries follow headings, so good headings mean better retrieval.
- Keep datastores **focused**: a 20-page product manual retrieves better than a 2,000-page dump.
- If answers drift off-topic, **reduce the number of retrieved chunks** or raise the threshold.
- Re-upload a document after editing it — the old chunks are not overwritten automatically.

## Related

- **[Notebooks](/help?topic=notebooks)** — build a whole document from your sources
- **[Bindings & models](/help?topic=bindings-and-models)** — vectorizers and profiles
- **[API reference](/help?topic=api-reference)** — `/lollms/v1/rag/query`

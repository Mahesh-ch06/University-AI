# RAG Specification

## Pipeline

```text
Document
 -> extraction
 -> cleaning
 -> metadata
 -> semantic chunking
 -> embedding
 -> ChromaDB
 -> retrieval
 -> optional reranking
 -> context assembly
 -> LLM
 -> answer + sources
```

## Metadata
At minimum retain:
- document_id
- title
- source
- document_type
- department
- publication_date if known
- effective_date if known
- version
- page number
- ingestion timestamp
- active status

## Retrieval
Start with configurable top-k retrieval. Evaluate several values rather than assuming
one is optimal.

Blocking ChromaDB operations must run through `app.db.chroma.run_chroma` so they do not
stall the async server loop; calls taking at least one second emit a `CHROMA_CALL_SLOW`
warning with thread-queue, lock-wait, and execution durations. Answer identity checks should
retrieve only a bounded set of documents relevant to the names being checked rather than
loading the full vector collection.

## Grounding
The generation prompt must distinguish:
- user question
- retrieved evidence
- conversation history

The model must not treat conversation history as authoritative university policy.

## No-result behavior
If retrieval confidence/evidence is inadequate:
- Do not invent an answer.
- Ask a clarifying question or say the information could not be verified.

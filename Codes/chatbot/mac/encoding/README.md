# Local tokenizer

`o200k_base.txt` is the unmodified public OpenAI vocabulary downloaded from
https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken.

SHA-256: `446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d`.
This is the expected hash in tiktoken 0.14.0's `openai_public.o200k_base`.
The local constructor uses that version's parameters; its MIT notice is
included in `LICENSE`. No conversation or document text is included here.

Loading validates the vocabulary hash. Token estimates are local estimates;
the configured gateway's reported usage remains authoritative.

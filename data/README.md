# Data

| File | What it is | In the repo? |
|---|---|---|
| `sample_requests.csv` | 1,680 made-up requests from sentence templates (`scripts/make_synthetic_sample.py`). For tests only. | Yes |
| `test_cases.json` | Four requests for the demo. Every name, NIC, phone number, card and address is invented. | Yes |
| `requests.csv` | The training data, made from the Bitext dataset by `scripts/prepare_data.py`. | No, download it |
| `requests.meta.json` | Dataset revision, row counts and file hash for the last download. | No, copy it to `docs/evidence/` |

## Source and licence

Training data: [Bitext Telco LLM Chatbot Training Dataset](https://huggingface.co/datasets/bitext/Bitext-telco-llm-chatbot-training-dataset) by Bitext Innovations, licensed under [CDLA-Sharing-1.0](https://cdla.dev/sharing-1-0/). It is a hybrid synthetic dataset with 26 intents in 7 categories. We use the `instruction` text and the `category` label.

`prepare_data.py` removes template placeholders, removes duplicates (the same set of words in any order), drops texts that appear under two categories, and takes up to 600 rows per category, spread evenly over the intents.

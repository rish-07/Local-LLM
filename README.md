# Local LLM Playground

A small local setup for running prompts against Gemma 4 (2B) through Ollama,
with automatic quality grading and a running log of everything asked until now.

## How it's set up

- **gemma4:e2b** generates every response.
- **qwen2.5:1.5b** grades each response, 1-5, with a short reason.

I originally planned to measure quality with MMLU (the standard multiple-choice
benchmark), and even got a working version of it running. But it needs a large
few-shot dataset and a lot of CPU time to produce a meaningful score, and I was
short on compute, resources and time for this assignment. Grading each response with a second model
instead was a faster way to get a real quality signal without needing hours of
compute — the score isn't as rigorous as a proper benchmark, but it's honest, and it does the job.

## Architecture

```
UI (Streamlit) --> Backend (FastAPI) --> Ollama (localhost:11434)
                         |
                         v
                results/query_log.csv
```

Everything goes through the backend, so the UI never talks to Ollama directly
and there's one single place that measures latency, tokens/sec, and quality.

## Setup

### 1. Install Ollama and pull the models

**Windows:**
```powershell
winget install Ollama.Ollama
ollama pull gemma4:e2b
ollama pull qwen2.5:1.5b
```

**macOS / Linux:**
```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull gemma4:e2b
ollama pull qwen2.5:1.5b
```

Check if both models are there:
```bash
ollama list
```

### 2. Python environment

```bash
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

## Running it

You need two terminals open, both with the venv active.

**Terminal 1 — backend:**
```bash
cd backend
uvicorn main:app --reload --port 8000
```
Check it's up: `curl http://localhost:8000/health` should return `{"status": "ok"}`.

**Terminal 2 — UI:**
```bash
cd ui
streamlit run app.py
```
Opens at `http://localhost:8501`.

## Using it

Type a prompt, hit Generate. You'll see:
- gemma4:e2b's response
- Latency and tokens/sec for that response
- A quality score (1-5) and reason from qwen2.5:1.5b, filled in automatically

The score and reason are editable — if you disagree with the auto-grade, adjust
the slider and the text, then hit Save quality. Everything (whether you edit it
or not) gets written to `results/query_log.csv`.

## Machine & model info

| | |
|---|---|
| Model | gemma4:e2b |
| Quantization | Q4_K_M |
| Context length | 131072 |
| Comparison / judge model | qwen2.5:1.5b |
| Context length | 32768  |
| RAM | 8GB DDR5 |
| Processor |	12th Gen Intel i5-12450H |
| OS |  Microsoft Windows 11 |

## Results

| Prompt | Latency (s) | Tokens/s | Quality | Note |
|---|---|---|---|---|
| What is the Capital of India? | 12.38 | 16.43 | 4 | The response is accurate as it correctly identifies New Delhi as the capital of India. However, it could be more helpful by providing a brief explanation or context about why it's considered the capital city. |
| A farmer has 15 sheep. All but 8 die in a storm. How many living sheep does the farmer have left? | 12.17 | 16.84 | 4 | The response is accurate but could be more clear by specifying that "all but 8" means 7 sheep died, leaving 8 living. |
| Which country won at Basketball olympics 2024? | 31.46 | 16.77 | 2 | The response is partially correct as it mentions the United States won gold for men's basketball. However, it should have mentioned about women's as well. Additionally, the response could be more helpful by providing a clear date |

## Screenshots

**User Interface:**
![UI](screenshorts/UI.png)

**Prompt | response | Quality grading :**
![Prompt | response | Quality grading ](screenshorts/prompt-and-response.png)

**Query History Table:**
![Query history](screenshorts/Query-history.png)

### Takeaway
- Gemma 4 (e2b) shows no awareness of events from 2026 onward, consistent with its training cutoff.
- Qwen2.5:1.5b is doing the grading here, its own limitations as a small model show up in the scores it gives, a couple of times it rated a subtly wrong answer as correct, or gave a 3-4 to something that was actually solid, so I'd treat these quality scores as a rough signal rather than ground truth.
- Since Gemma and Qwen are different models, Ollama has to swap which model is loaded in memory between step 1 and step 2 that causes laggy feeling in the UI.
- the backend calls Qwen after Gemma generates it's response so the latency feels higher, but actually it's not.

## Troubleshooting

- **"Could not reach Ollama"** — make sure `ollama serve` is running and both
  models are pulled (`ollama list`).
- **UI can't reach the backend** — the backend needs to be running in its own
  terminal before you start the UI.
- **"Could not write to query_log.csv"** — probably open in Excel or another
  program. Close it and try again.
- **First response feels slow** — the first call loads the model into memory;
  it's faster after that.

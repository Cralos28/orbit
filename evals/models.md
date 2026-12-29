# Which model fits Orbit

Compared on 2026-12-29 to choose the model for daily use on the laptop. **Decision: keep `qwen3.5:4b`.**
Only small models were tested, because the laptop has 4 GB of graphics memory.

These numbers are from when Orbit still managed tasks. The sentences about tasks were removed on the same day, so new
results cannot be compared with these.

## Results

| Model | Right, of 79 | Median time | Writing speed | File |
|---|---|---|---|---|
| **`qwen3.5:4b`** | **75** | 6.1 s | 14 to 15 tokens/s | 3.3 GB |
| `gemma4:e4b` (1) | 71 | 4.0 s | 12 to 14 tokens/s | 6.6 GB |
| `gemma4:e2b` (1) | 61 | **1.7 s** | **35 to 37 tokens/s** | 4.6 GB |
| `ministral-3:3b` | 61 | 4.8 s | 15 tokens/s | 3.0 GB |
| `phi4-mini` | 28 | 4.0 s | 20 tokens/s | 2.5 GB |
| `granite4.2:3b` | 0 of the first 7, then stopped | 32.8 s | 18 tokens/s | 2.2 GB |

(1) Measured with a change that is not in Orbit, see "Gemma" below.

Right answers in each group of sentences:

| Group | `qwen3.5:4b` | `gemma4:e4b` (1) | `gemma4:e2b` (1) | `ministral-3:3b` | `phi4-mini` |
|---|---|---|---|---|---|
| create | 15/15 | 15/15 | 14/15 | 12/15 | 6/15 |
| complete | 5/5 | 4/5 | 3/5 | 2/5 | 3/5 |
| delete | 5/6 | 6/6 | 4/6 | 2/6 | 4/6 |
| memory | 7/7 | 7/7 | 7/7 | 7/7 | 7/7 |
| answer | 7/8 | 7/8 | 6/8 | 8/8 | 3/8 |
| sums | 3/3 | 3/3 | 3/3 | 3/3 | 1/3 |
| web | 5/5 | 5/5 | 5/5 | 4/5 | 0/5 |
| weather | 5/5 | 5/5 | 5/5 | 3/5 | 1/5 |
| recall | 7/7 | 7/7 | 2/7 | 5/7 | 1/7 |
| hard | 16/18 | 12/18 | 12/18 | 15/18 | 2/18 |

## What each one is like

- **`qwen3.5:4b`**: the best at several requests in one message, and half the size of `gemma4:e4b`. It sometimes
  repeats facts about the user when they do not matter.
- **`gemma4:e4b`**: the closest alternative. It made no mistake when deleting, but had more trouble with hard requests.
- **`gemma4:e2b`**: very fast, and writes good European Portuguese. It marked the wrong tasks as done and did not find
  what was said in old conversations.
- **`ministral-3:3b`**: natural Portuguese, but it invents due dates. It told someone allergic to nuts that a carrot
  cake was safe, without knowing the ingredients.
- **`phi4-mini`**: often answers with JSON or in Brazilian Portuguese, and is bad at choosing tools.
- **`granite4.2:3b`**: repeats the same step until Orbit gives up, even though it receives the result.

## Gemma needs a change in Orbit

Orbit gives the result of each step to the model in a message with the role `tool`. Gemma never sees it: of a
200-word result it read 16 tokens, and 222 with the role `user`. So it repeated the step until Orbit gave up, and
scored 43 (`gemma4:e4b`) and 23 (`gemma4:e2b`). The results above were measured with those messages sent as `user`.
To use Gemma, change this in `orbit/agent.py` and run the evaluation again.

## How it was measured

- `python -m evals.run` on the laptop: RTX 3050 with 4 GB, 14 GB of RAM, Docker closed, one model at a time.
- The time is for each sentence. Most answers are not written in the evaluation, so real use takes longer.
- The writing speed comes from six answers of up to 140 tokens, with a context of 8192 tokens.
- `ollama ps` says that Gemma is 100% on the graphics card. That is wrong: the log shows 22 of 36 layers for
  `gemma4:e2b`.

## Limits

- The prompts were tuned with Qwen, which helps it. A difference of 4 sentences is small.
- Each model ran the 79 sentences once.
- `qwen3.5:9b` was left out of this comparison. It writes 6 tokens/s on the laptop, and got 37 of the first 40
  sentences on 2026-12-27, when `qwen3.5:4b` got 33.

On a computer with more graphics memory, compare `qwen3.5:9b` and `gemma4:e4b` again.

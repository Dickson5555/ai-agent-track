# Tool Calling Intro

A minimal example of LLM tool calling (function calling) using the Groq API.

## What is a tool call?

Normally an LLM replies with text. With tool calling, you describe a Python
function to the model (name, description, parameters). When a question needs
that function, the model does not run it. It replies with a request, such as
"call `lookup_order_status` with `order_id='A123'`". Your code then:

1. Parses the request and runs the real function.
2. Sends the result back as a `tool` message.
3. The model uses that result to write the final answer.

This means answers come from your data instead of the model's guesses.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate      e
pip install -r requirements.txt
cp .env.example .env           
```

Get a free key at https://console.groq.com.

## Run

Open `tool_calling.ipynb` and run the cells in order. Cells 3 and 4 show a
known order (A123) and an unknown order (Z999).

## Files

- `tools.py`: fake order data, `lookup_order_status`, and the tool schema
- `tool_calling.ipynb`: the tool-calling loop with visible output
- `.env.example`: template for the required environment variable
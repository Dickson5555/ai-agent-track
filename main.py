import os
from dotenv import load_dotenv
from groq import Groq
from tools import TOOLS

load_dotenv()
client = Groq(api_key=os.environ["GROQ_API_KEY"])
MODEL = "openai/gpt-oss-120b" 

messages = [{"role": "user", "content": "What's the status of order A123?"}]

# response = client.chat.completions.create(
#     model=MODEL,
#     messages=messages,
#     tools=TOOLS,
#     tool_choice="auto",
# )

# print(response.choices[0].message)


import json
from tools import TOOLS, lookup_order_status

# Mapping tool names to the model
AVAILABLE_FUNCTIONS = {"lookup_order_status": lookup_order_status}


def ask(question: str) -> str:
    messages = [{"role": "user", "content": question}]

    # model should decides whether to call a tool
    response = client.chat.completions.create(
        model=MODEL, messages=messages, tools=TOOLS, tool_choice="auto"
    )
    msg = response.choices[0].message
    print("\n RAW TOOL-CALL STEP ")
    print(msg)

    # If no tool was requested, the model should answered directly
    if not msg.tool_calls:
        return msg.content

    # Keeping  the assistant's tool-call message in the history
    messages.append(msg)

    # Runming each requested tool and appending  its result
    for call in msg.tool_calls:
        func = AVAILABLE_FUNCTIONS[call.function.name]
        args = json.loads(call.function.arguments)
        result = func(**args)
        print(f"\n TOOL RAN: {call.function.name}({args}) -> {result}")

        messages.append(
            {
                "role": "tool",
                "tool_call_id": call.id,  
                "name": call.function.name,
                "content": json.dumps(result),
            }
        )

    # the  model writes the final answer using the tool result
    final = client.chat.completions.create(
        model=MODEL, messages=messages, tools=TOOLS
    )
    return final.choices[0].message.content


if __name__ == "__main__":
    print("\n FINAL:", ask("What's the status of order A123?"))
    print("\n FINAL:", ask("What's the status of order Z999?"))
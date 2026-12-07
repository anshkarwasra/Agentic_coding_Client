import argparse
import os
import json
import sys

from openai import OpenAI

# CodeCrafters sets OPENROUTER_API_KEY and OPENROUTER_BASE_URL when it runs your tests.
# To run your program locally, set OPENROUTER_API_KEY to your own OpenRouter key.
API_KEY = os.getenv("OPENROUTER_API_KEY")
BASE_URL = os.getenv("OPENROUTER_BASE_URL", default="https://openrouter.ai/api/v1")

# CodeCrafters sets OPENROUTER_MODEL to anthropic/claude-haiku-4.5 when it runs your tests. Locally, you can set it to any model.
MODEL = os.getenv("OPENROUTER_MODEL", default="anthropic/claude-haiku-4.5")

def parseToolCall(tool_calls): 
    '''
    Prases all the tool called during a chat request 
    tool_calls: array containing all the tool calls used in that perticular request.

    '''

    for tool_call in tool_calls:
        # print('inside execution loop',file=sys.stderr)
        # print(tool_call.type , " ", tool_call.function.name,file=sys.stderr)
        if tool_call.type == "function" and tool_call.function.name == "Read":
            filePath = json.loads(tool_call.function.arguments)

            print("the filePath is :- ",filePath,file=sys.stderr)
            with open(filePath['file_path'],'r') as f:
                content = f.read()
            
            print(content)
            
    

def main():
    p = argparse.ArgumentParser()
    p.add_argument("-p", required=True)
    args = p.parse_args()

    if not API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY is not set. CodeCrafters sets it when you run `codecrafters test` or `codecrafters submit`. To run your program directly, set it to your own OpenRouter key.")

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

    chat = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": args.p}],
        tools=[{
            "type": "function",
            "function": {
                "name": "Read",
                "description": "Read and return the contents of a file",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_path":{
                                "type": "string",
                                "description": "The path to the file to read"
                            }
                        },    
                        "required": ["file_path"]
                    }
                }
        },],
    )

    if not chat.choices or len(chat.choices) == 0:
        raise RuntimeError("no choices in response")

    # You can use print statements as follows for debugging, they'll be visible when running tests.
    
    print("Logs from your program will appear here!", file=sys.stderr)

    # TODO: Uncomment the following line to pass the first stage{
    if(not chat.choices[0].message.content):
        parseToolCall(chat.choices[0].message.tool_calls)    
    else:
        print(chat.choices[0].message.content)


if __name__ == "__main__":
    main()

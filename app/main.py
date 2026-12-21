import argparse
import os
import json
import sys
import subprocess
from app.lspClient.lsp_client import LSPClient
import shlex
from subprocess import CalledProcessError
from openai import OpenAI

# CodeCrafters sets OPENROUTER_API_KEY and OPENROUTER_BASE_URL when it runs your tests.
# To run your program locally, set OPENROUTER_API_KEY to your own OpenRouter key.
API_KEY = os.getenv("OPENROUTER_API_KEY")
BASE_URL = os.getenv("OPENROUTER_BASE_URL", default="https://openrouter.ai/api/v1")

# CodeCrafters sets OPENROUTER_MODEL to anthropic/claude-haiku-4.5 when it runs your tests. Locally, you can set it to any model.
MODEL = os.getenv("OPENROUTER_MODEL", default="anthropic/claude-haiku-4.5")

def parseToolCall(tool_call,lsp_client=None): 
    '''
    Prases  the tool called during a chat request 
    tool_call: the tool call used in that perticular request.

    '''
    if tool_call.type == "function" and tool_call.function.name == "Read":
        filePath = json.loads(tool_call.function.arguments)

        print("this is read command",file=sys.stderr)
        with open(filePath['file_path'],'r') as f:
            content = f.read()
            
        return { 'content': content, 'id': tool_call.id }
    elif tool_call.type == "function" and tool_call.function.name == "Write":
        print('this is a write command',file=sys.stderr)
        arguments = json.loads(tool_call.function.arguments)
        with open(arguments['file_path'],'w') as f:
            f.write(arguments['content'])
        return { "content" : arguments['content'] , "id": tool_call.id }    
    elif tool_call.type == "function" and tool_call.function.name == "Bash":
        print('this is a bash command',file=sys.stderr)
        arguments = json.loads(tool_call.function.arguments)
        try:
            out = subprocess.run(shlex.split(arguments["command"]),capture_output=True,text=True)
            return { "content": out.stdout,"id":tool_call.id }
        except Exception as e:
            return { "content":str(e),"id": tool_call.id }
    elif tool_call.type == "function" and tool_call.function.name == "LSP":
        if lsp_client:
            print("executing a LSP tool call",file=sys.stderr)
            arguments = json.loads(tool_call.function.arguments)
            res       = lsp_client.request(arguments["operation"],arguments[1:])
            return {"content":res,"id":tool_call.id}
             
            
            
    

def main():
    p = argparse.ArgumentParser()
    p.add_argument("-p", required=True)
    args = p.parse_args()

    if not API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY is not set. CodeCrafters sets it when you run `codecrafters test` or `codecrafters submit`. To run your program directly, set it to your own OpenRouter key.")

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

    messages = [{"role": "user", "content": args.p}]
    print("Logs from your program will appear here!", file=sys.stderr)
    lsp_client = LSPClient()
    if not lsp_client:
        print("lsp client is not initialized",file=sys.stderr)
    while True:
        chat = client.chat.completions.create(
            model=MODEL,
            messages=messages,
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
            },
            {
                "type": "function",
                "function": {
                    "name": "Write",
                    "description": "Write content to a file",
                    "parameters": {
                    "type": "object",
                    "required": ["file_path", "content"],
                    "properties": {
                        "file_path": {
                        "type": "string",
                        "description": "The path of the file to write to"
                        },
                        "content": {
                        "type": "string",
                        "description": "The content to write to the file"
                        }
                    }
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "Bash",
                    "description": "Execute a shell command",
                    "parameters": {
                    "type": "object",
                    "required": ["command"],
                    "properties": {
                        "command": {
                        "type": "string",
                        "description": "The command to execute"
                        }
                    }
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "LSP",
                    "description": "Returns the file, line, and character where a symbol is defined.",
                    "parameters": {
                    "type": "object",
                    "properties": {
                        "operation": {
                        "type": "string",
                        "enum": ["goToDefinition"]
                        },
                        "filePath": {
                        "type": "string",
                        "description": "Absolute path, or a path relative to the agent's current working directory."
                        },
                        "line": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "1-based line number of the symbol."
                        },
                        "character": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "1-based character offset in UTF-16 code units (same as character count for ASCII)."
                        }
                    },
                    "required": ["operation", "filePath", "line", "character"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "LSP",
                    "description": "Returns the file, line, and character where a symbol is defined.",
                    "parameters": {
                    "type": "object",
                    "properties": {
                        "operation": {
                        "type": "string",
                        "enum": ["goToDefinition"]
                        },
                        "filePath": {
                        "type": "string",
                        "description": "Absolute path, or a path relative to the agent's current working directory."
                        },
                        "line": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "1-based line number of the symbol."
                        },
                        "character": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "1-based character offset in UTF-16 code units (same as character count for ASCII)."
                        }
                    },
                    "required": ["operation", "filePath", "line", "character"]
                    }
                }
            },
            ])
        if not chat.choices or len(chat.choices) == 0:
            raise RuntimeError("no choices in response")
        if(not chat.choices[0].message.tool_calls):
            print(chat.choices[0].message.content)
            break
        messages.append(chat.choices[0].message)
        
        
        
        for tool_call in chat.choices[0].message.tool_calls:
            res = parseToolCall(tool_call,lsp_client=lsp_client)
            print('the tool call output:- ',res['content'],' ',res['id'],file=sys.stderr)
            messages.append({
                "role": "tool",
                "tool_call_id" : res['id'],
                "content" : res['content']
            })




    # You can use print statements as follows for debugging, they'll be visible when running tests.
    

    


if __name__ == "__main__":
    main()

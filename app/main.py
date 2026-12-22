import argparse
import os
import json
import sys
import subprocess
from urllib.parse import unquote,urlparse
from pathlib import Path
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
        arguments = json.loads(tool_call.function.arguments)

        print("this is read command",file=sys.stderr)
        with open(arguments['file_path'],'r') as f:
            content = f.read()
        if lsp_client:
            document_versions = getattr(lsp_client,"document_versions",None)
            file_path = Path(arguments["file_path"]).resolve()
            uri = file_path.as_uri()
            if document_versions is None:
                document_versions = {}
                lsp_client.document_versions = document_versions
            if uri not in document_versions:
                language_map = getattr(lsp_client, "extension_to_language", None)
                if language_map is None:
                    language_map = getattr(lsp_client, "extensionToLanguage", {})
                try:
                    langId = language_map[file_path.suffix]
                    
                    didOpenParams = {
                        "uri": uri,
                        "languageId": langId,
                        "version": 1,
                        "text": file_path.read_text(),
                    }
                    lsp_client.notify("textDocument/didOpen", {"textDocument": didOpenParams})
                    document_versions[uri] = 1
                except:
                    pass
            
            
        return { 'content': content, 'id': tool_call.id }
    elif tool_call.type == "function" and tool_call.function.name == "Write":
        print('this is a write command',file=sys.stderr)
        
        arguments = json.loads(tool_call.function.arguments)
        with open(arguments['file_path'],'w') as f:
            f.write(arguments['content'])
        if lsp_client:
            document_versions = getattr(lsp_client,"document_versions",None)
            file_path = Path(arguments["file_path"]).resolve()
            uri = file_path.as_uri()
            if document_versions is None:
                document_versions = {}
                lsp_client.document_versions = document_versions
            if uri in document_versions:
                updatedVersion = document_versions[uri] +1
                writeNotifyParams = {
                    "textDocument" : { "uri":uri,"version": updatedVersion },
                    "contentChanges" : [{"text":arguments['content']}]
                }
                document_versions[uri] = updatedVersion
                lsp_client.notify("textDocument/didChange",writeNotifyParams)
            else:
                language_map = getattr(lsp_client, "extension_to_language", None)
                if language_map is None:
                    language_map = getattr(lsp_client, "extensionToLanguage", {})
                try:
                    langId = language_map[file_path.suffix]
                    lsp_client.notify("textDocument/didOpen",{"textDocument":{
                        "uri": uri,
                        "languageId": langId,
                        "version": 1,
                        "text": file_path.read_text(),
                    }})
                    document_versions[uri] = 1
                except:
                    pass
            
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
            # print("executing a LSP tool call",file=sys.stderr)
            arguments = json.loads(tool_call.function.arguments)
            document_versions = getattr(lsp_client, "document_versions", None)
            if document_versions is None:
                document_versions = {}
                lsp_client.document_versions = document_versions
            file_path = Path(arguments["filePath"]).resolve()
            uri = file_path.as_uri()

            if uri not in document_versions:
                language_map = getattr(lsp_client, "extension_to_language", None)
                if language_map is None:
                    language_map = getattr(lsp_client, "extensionToLanguage", {})
                langId = language_map[file_path.suffix]
                    
                didOpenParams = {
                    "uri": uri,
                    "languageId": langId,
                    "version": 1,
                    "text": file_path.read_text(),
                }
                lsp_client.notify("textDocument/didOpen", {"textDocument": didOpenParams})
                document_versions[uri] = 1
            defParams = {
                "textDocument": {"uri": uri},
                "position": {
                    "line": arguments["line"] - 1,
                    "character": arguments["character"] - 1,
                },
            }
            if arguments["operation"] == "goToDefinition":
                res = lsp_client.request("textDocument/definition", defParams)
                if not res:
                    return {"content": "Definition not found", "id": tool_call.id}

                location = res[0] if isinstance(res, list) else res
                target_path = Path(unquote(urlparse(location["uri"]).path)).resolve()
                rel_path = os.path.relpath(target_path, Path.cwd())
                start = location["range"]["start"]
                content = f"Defined in {rel_path}:{start['line'] + 1}:{start['character'] + 1}"
                return {"content": content, "id": tool_call.id}
            elif arguments["operation"] == "findReferences":
                defParams["context"] = { "includeDeclaration": True }
                res = lsp_client.request("textDocument/references",defParams)
                refFiles = set()
                if isinstance(res,list):
                    outStr = ''
                    for ref in res:
                        target_path = Path(unquote(urlparse(ref["uri"]).path)).resolve()
                        rel_path = os.path.relpath(target_path,Path.cwd())
                        if not rel_path in refFiles:
                            refFiles.add(rel_path)
                            outStr += f'{rel_path}:\n'
                        start = ref["range"]["start"]
                        outStr += f"Line {start["line"]+1}:{start["character"]+1}\n"
                    content = f"found {len(res)} references accross {len(refFiles)} files: \n"+outStr
                    return {"content":content,"id":tool_call.id}
                        
                
            
             
            
            
    

def main():
    p = argparse.ArgumentParser()
    p.add_argument("-p", required=True)
    args = p.parse_args()

    if not API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY is not set. CodeCrafters sets it when you run `codecrafters test` or `codecrafters submit`. To run your program directly, set it to your own OpenRouter key.")

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

    messages = [{"role": "user", "content": args.p}]
    print("Logs from your program will appear here!", file=sys.stderr)
    lsp_client = None
    try:
        lsp_client = LSPClient()
    except Exception as e:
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
                        "enum": ["goToDefinition","findReferences"]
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

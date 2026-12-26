import argparse
import os
import json
import sys
import subprocess
import re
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



def parseToolCall(tool_call,lsp_client=None,agent_client=None): 
    '''
    Prases  the tool called during a chat request 
    tool_call: the tool call used in that perticular request.

    '''
    if tool_call.type == "function" and tool_call.function.name == "Read":
        arguments = json.loads(tool_call.function.arguments)

        print("this is read command",file=sys.stderr)
        try:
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
        except Exception as e:
            return {'content':f"Failed to read file {arguments['file_path']}: {e}",'id': tool_call.id}
    elif tool_call.type == "function" and tool_call.function.name == "Write":
        print('this is a write command',file=sys.stderr)
        
        arguments = json.loads(tool_call.function.arguments)
        try:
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
                    lsp_client.notify("textDocument/didChange",writeNotifyParams)
                    document_versions[uri] = updatedVersion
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
        except Exception as e:
            return {'content': f"failed to write in file {arguments['file_path']}: {e}",'id':tool_call.id}  
    elif tool_call.type == "function" and tool_call.function.name == "Bash":
        print('this is a bash command',file=sys.stderr)
        arguments = json.loads(tool_call.function.arguments)
        try:
            out = subprocess.run(arguments["command"],shell=True,capture_output=True,text=True)
            return { "content": (out.stdout or "") + (out.stderr or ""),"id":tool_call.id }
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
    elif tool_call.type == 'function' and tool_call.function.name == "Skill":
        arguments = json.loads(tool_call.function.arguments)
        if arguments["name"] in os.listdir(".claude/skills"):
            with open(f".claude/skills/{arguments["name"]}/SKILL.md","r") as f:
                fileContent = f.read()
                header_match = re.search(r"(?s)^---\s*\n(.*?)\n---",fileContent)
                header = header_match.group(1) if header_match else ""
                match = re.search(r"(?s)^---\s*\n.*?\n---\s*(.*)$",fileContent)
                if len(header.split("\n")) > 2 and header.split("\n")[2] == 'context: fork' and agent_client:
                    agentMsg = match.group(1).strip() if match else ""
                    print("the agent msg is :- ",agentMsg,file=sys.stderr)
                    messages = [{"role":"user","content":agentMsg}]
                    subAgent = agent_client.chat.completions.create(
                        model=MODEL,
                        messages=messages,
                        tools=[]
                    )
                    content = subAgent.choices[0].message.content or ""
                else:    
                    content = match.group(1).strip()
                    try:
                        args = arguments["args"].split(" ")
                        content = replace_placeholders(match.group(1).strip(),args," ".join(args))
                    except:
                        pass
                return {
                    "content": content,
                    "id": tool_call.id
                }
            
            

def get_document_versions(lsp_client):
    versions = getattr(lsp_client, "document_versions", None)
    if versions is None:
        versions = {}
        lsp_client.document_versions = versions
    return versions                        
                
         
             
def collect_new_diagnostics(lsp_client):
    if lsp_client is None:
        return None

    cursor = getattr(lsp_client, "notification_cursor", 0)
    batch = lsp_client.notifications(after=cursor, timeout_ms=0)
    lsp_client.notification_cursor = batch["cursor"]
    current_diagnostics = getattr(lsp_client, "current_diagnostics", {})
    shown_diagnostics = getattr(lsp_client, "shown_diagnostics", {})
    updated_uris = set()

    for notification in batch.get("notifications", []):
        if notification.get("method") != "textDocument/publishDiagnostics":
            continue
        params = notification["params"]
        uri = params["uri"]
        version = params.get("version")
        if version is not None and version != get_document_versions(lsp_client).get(
            uri
        ):
            continue
        current_diagnostics[uri] = params.get("diagnostics", [])
        updated_uris.add(uri)

    lsp_client.current_diagnostics = current_diagnostics
    new_by_uri = {}
    for uri in updated_uris:
        diagnostics = current_diagnostics[uri]
        previously_shown = shown_diagnostics.get(uri, set())
        new_diagnostics = [
            diagnostic
            for diagnostic in diagnostics
            if json.dumps(diagnostic, sort_keys=True) not in previously_shown
        ]
        shown_diagnostics[uri] = {
            json.dumps(diagnostic, sort_keys=True) for diagnostic in diagnostics
        }
        if new_diagnostics:
            new_by_uri[uri] = new_diagnostics
    lsp_client.shown_diagnostics = shown_diagnostics

    if not new_by_uri:
        return None
    sections = []
    for uri, diagnostics in new_by_uri.items():
        path = Path(unquote(urlparse(uri).path)).resolve()
        relative_path = os.path.relpath(path, Path.cwd())
        lines = [f"{relative_path}:"]
        for diagnostic in diagnostics:
            start = diagnostic["range"]["start"]
            lines.append(
                f"  [Line {start['line'] + 1}:{start['character'] + 1}] {diagnostic['message']}"
            )
        sections.append("\n".join(lines))
    return (
        "<new-diagnostics>The following new diagnostic issues were detected:\n\n"
        + "\n\n".join(sections)
        + "</new-diagnostics>"
    )


def append_diagnostic_feedback(messages, diagnostic_feedback):
    for message in reversed(messages):
        if message.get("role") == "tool":
            previous_content = message.get("content") or ""
            message["content"] = f"{previous_content}\n\n{diagnostic_feedback}".strip()
            return
    messages.append({"role": "user", "content": diagnostic_feedback})

def load_skill()-> dict:
    skillStr = ''
    try:
        skills = os.listdir(".claude/skills")
    except Exception as e:
        return
    for skill in skills:
        with open(f".claude/skills/{skill}/SKILL.md",'r') as md_file:
            match = re.search(r"(?s)^---\s*\n(.*?)\n---",md_file.read())
            frontmatter = match.group(1) if match else None
            if frontmatter:
                # print("[load skill] added the following skill :- ",frontmatter,file=sys.stderr)
                skillStr += frontmatter + '\n'
    return {
            "role":"system",
            "content":"You have access to the following skills:- \n\n"+skillStr +"\n"+"If a skill matches the user's request, call the Skill tool with its name and follow the instructions it returns."
    }

def replace_placeholders(body: str, args: list[str], full_args: str) -> str:
    def replacer(match: re.Match) -> str:
        token = match.group(0)
        if token == "$ARGUMENTS":
            return full_args
        index = int(match.group(1))
        # Return the argument if it exists, otherwise leave the placeholder as-is
        return args[index] if index < len(args) else token

    return re.sub(r"\$ARGUMENTS|\$(\d+)", replacer, body)

def invoke_skill(user_prompt: str):
    prompts = [user_prompt]
    skills_available = os.listdir(".claude/skills")
    if user_prompt[0] == '/':
        skills , args = [],[]
        for arg in user_prompt.split(" "):
            if arg[0] == '/' and arg[1:] in skills_available:
                skills.append(arg[1:])
            else:
                args.append(arg)
        for skillName in skills:
            with open(f".claude/skills/{skillName}/SKILL.md","r") as f:
                match = re.search(r"(?s)^---\s*\n.*?\n---\s*(.*)$",f.read())
                prompts.append(replace_placeholders(match.group(1).strip(),args," ".join(args)) if match else None)
                # print("[Invoke Skill] the entire body is :- ",f.read(),file=sys.stderr)
                # print("[Invoke Skill] found the following match for body :- ",prompt,file=sys.stderr) 
    return prompts
                

def main():
    p = argparse.ArgumentParser()
    p.add_argument("-p", required=True)
    args = p.parse_args()

    if not API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY is not set. CodeCrafters sets it when you run `codecrafters test` or `codecrafters submit`. To run your program directly, set it to your own OpenRouter key.")

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
    if load_skill():
        messages = [load_skill()]
        usrMsgs  = [{"role":"user","content":prompt} for prompt in invoke_skill(args.p)]
        messages.extend(usrMsgs)  
    else:
        messages = [{"role":"user","content":args.p}]
    print("Logs from your program will appear here!", file=sys.stderr)
    lsp_client = None
    try:
        lsp_client = LSPClient().from_environment()
    except Exception as e:
        print("lsp client is not initialized",file=sys.stderr)
    while True:
        diagnostic_feedback = collect_new_diagnostics(lsp_client)
        if diagnostic_feedback:
            append_diagnostic_feedback(messages,diagnostic_feedback)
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
            {
                "type": "function",
                "function": {
                "name": "Skill",
                "description": "Load a skill's instructions into the conversation",
                "parameters": {
                    "type": "object",
                    "required": ["name"],
                    "properties": {
                    "name": { "type": "string", "description": "The name of the skill to use" },
                    "args": { "type": "string", "description": "Optional arguments for the skill" }
                    }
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
            res = parseToolCall(tool_call,lsp_client=lsp_client,agent_client=client)
            messages.append({
                "role": "tool",
                "tool_call_id" : res['id'],
                "content" : res['content']
            })




    # You can use print statements as follows for debugging, they'll be visible when running tests.
    

    


if __name__ == "__main__":
    main()

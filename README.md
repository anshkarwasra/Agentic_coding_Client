# Local AI Coding Harness

A lightweight harness for running an AI coding assistant against local
workspaces. It connects to an OpenAI-compatible API and gives the model an
agent loop with tools for reading and writing files, running shell commands,
and working with local code.

The harness also supports Language Server Protocol (LSP) features such as
go-to-definition, find-references, and live diagnostics, so the model can
understand symbol relationships and react to issues in the workspace. Local
skills from `.claude/skills` can be loaded into the conversation, including
skills that run in a forked sub-agent.


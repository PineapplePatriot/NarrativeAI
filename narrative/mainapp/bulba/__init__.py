"""
Penafora, the setup assistant: a talking quill that sets up NarrativeAI through conversation.

- agent.py    the conversation loop, Penafora's instructions and the tools it can call
- actions.py  what happens when you press Apply (and Undo) on one of its proposals
- progress.py how far the setup has come (the side panel's steps)
- watch.py    Penafora Watch: reads a chat now and then for habits that keep repeating, and the reply pace

Penafora runs on a model we choose (ai_client.BULBA_MODEL) through the user's OpenRouter or NanoGPT key.
Every writing sample it shows comes from the model the user will actually chat with.
"""

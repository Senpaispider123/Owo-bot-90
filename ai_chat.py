"""Local text-only assistant. No credentials, tools or Discord actions."""
import asyncio
import os
import re
import time
from pathlib import Path
import aiohttp

URL = 'http://127.0.0.1:11434/api/chat'
SYSTEM = ("You are OwO, a friendly Discord AI. Reply in one to three short sentences. "
          "Use casual English for English and Roman Hindi mixed with English for Hinglish. "
          "Understand slang and spelling mistakes. Never claim to perform actions or see other messages. "
          "Never ask for passwords, tokens or private details. Keep it family-friendly. "
          "For music suggest owo play followed by the song. For commands suggest owo help.")
history = {}
lock = asyncio.Lock()
process = None
model = 'qwen2.5:0.5b'


def memory_mb():
    try:
        return int(Path('/sys/fs/cgroup/memory.max').read_text()) // 1048576
    except (ValueError, OSError):
        return 0


async def generate(messages, limit=100):
    payload = dict(model=model, stream=False, keep_alive='20s',
                   messages=[dict(role='system',content=SYSTEM),*messages],
                   options=dict(num_ctx=1024,num_batch=32,num_predict=limit,num_thread=1,temperature=0.65))
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=40)) as client:
        async with client.post(URL,json=payload) as resp:
            resp.raise_for_status()
            answer=(await resp.json())['message']['content'].strip()
            if not answer or '<think>' in answer:
                raise ValueError('No answer')
            return re.sub(r'https?://\S+', '[link omitted]',answer)[:1600]


async def start():
    global process
    binary='/usr/bin/ollama'
    if not Path(binary).exists():
        return
    mb=memory_mb()
    print('Chat memory limit MB',mb,flush=True)
    if mb and mb<920:
        print('Chat kept in basic mode for memory',flush=True)
        return
    env=dict(PATH=os.environ['PATH'],HOME='/tmp',OLLAMA_MODELS='/models',
             OLLAMA_HOST='127.0.0.1:11434',OLLAMA_NUM_PARALLEL='1',OLLAMA_NO_CLOUD='1')
    try:
        process=await asyncio.create_subprocess_exec(binary,'serve',env=env,
            stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL)
        await asyncio.sleep(12)
        async with lock:
            test=await generate([dict(role='user',content='Say hello in Hinglish.')],32)
            print('AI chat generation passed',len(test),flush=True)
            if mb:
                print('Chat memory MB',int(Path('/sys/fs/cgroup/memory.current').read_text())//1048576,flush=True)
    except Exception as exc:
        print('AI chat startup issue',type(exc).__name__,getattr(exc,'status',None),process.returncode if process else None,flush=True)


async def reply(key,prompt,fallback):
    now=time.monotonic()
    for old,(until,_) in list(history.items()):
        if until<=now:
            history.pop(old,None)
    if prompt.strip().casefold() in ('reset','forget','clear'):
        history.pop(key,None)
        return "Chat memory cleared for you in this channel."
    if not prompt or prompt.casefold()=='help':
        return "Mention me or use `owo chat <message>`. I remember three exchanges here for 10 minutes. Use `owo chat reset` to forget."
    if process is None or process.returncode is not None:
        return fallback
    if len(prompt)>600:
        return "Please keep your chat message under 600 characters."
    if lock.locked():
        return "I'm answering another message. Try again in a few seconds."
    async with lock:
        messages=history.get(key,(0,[]))[1]+[dict(role='user',content=prompt)]
        try:
            result=await generate(messages)
        except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,KeyError,TypeError):
            return fallback
        if len(history)>=500 and key not in history:
            history.pop(next(iter(history)))
        until=time.monotonic()+600
        history[key]=(until,(messages+[dict(role='assistant',content=result)])[-6:])
        def expire():
            if history.get(key,(0,))[0]==until:
                history.pop(key,None)
        asyncio.get_running_loop().call_later(600,expire)
        return result

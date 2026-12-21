import sqlite3, random, json, time, re

animals = dict(mouse=1, frog=1, finch=1, fox=2, otter=2, lynx=3, crane=3, phoenix=5)
shop = dict(compass=80, shield=150, crown=400)
usage = "hunt • zoo • team [animal] • battle @player • cash • cf • daily • work • shop • buy item • inventory • sell animal • give @player amount • pray [@player] • profile • leaderboard • help"

def fresh():
    return dict(coins=0, bank=0, pets={}, items=[], team='', xp=0, rep=0, wins=0, timers={})

def total(player):
    return player['coins'] + player.get('bank', 0)


def play(p, players, cmd, args, target):
    pets, items = p['pets'], p['items']
    name = args[0] if args else ''
    def earn(n):
        p['coins'] += n
        return f"+{n} Cowoncy · Balance {total(p)}"
    def power(player):
        return 3*animals[player['team']] + player['xp']//50 + 2*('shield' in player['items'])
    now = int(time.time())
    cooldown = dict(daily=86400, work=300, hunt=15, battle=60, pray=43200).get(cmd)
    if cooldown and p['timers'].get(cmd,0)>now:
        return f"Try again <t:{p['timers'][cmd]}:R>."
    if cmd == 'battle':
        if not target or target not in players or players[target] is p:
            return 'Mention another player who has started in this server.'
        other = players[target]
    if cmd == 'hunt':
        pet = random.choices(list(animals), weights=[24,22,20,12,12,5,4,1])[0]
        pets[pet] = pets.get(pet,0)+1
        p['team'] = p['team'] or pet
        p['xp'] += 10 if 'compass' in items else 5
        result = f"🌿 Found a **{pet}** · Power {animals[pet]*3} · {pets[pet]} collected"
    elif cmd == 'zoo':
        return '\n'.join(f"{k} × {v} · base power {3*animals[k]}" for k,v in pets.items()) or 'Use hunt first.'
    elif cmd == 'team':
        if name:
            if not pets.get(name): return 'Choose a pet from your zoo.'
            p['team']=name
        return f"Active companion · {p['team']} · Power {power(p)}" if p['team'] else 'Use hunt first.'
    elif cmd == 'battle':
        if not p['team'] or not other['team']: return 'Both players need a companion.'
        a,b = power(p),power(other)
        p['xp'] += 5
        p['wins'] += int(a>b)
        result = f"{p['team']} {a} vs {other['team']} {b} · " + ('Victory!' if a>b else 'Draw' if a==b else 'Defeat') + ' · +5 XP'
    elif cmd == 'daily': result=earn(100)
    elif cmd == 'work': result=earn(20)
    elif cmd == 'cf':
        if args:
            return "Use `owo cf` with no amount. Every flip is free."
        side = random.choice(('Heads','Tails'))
        return f"**{side}!** · {earn(1)}"
    elif cmd == 'cash': return f"Balance · {total(p)} Cowoncy"
    elif cmd == 'shop': return 'Compass 80 · double hunt XP\nShield 150 · +2 power\nCrown 400 · profile badge'
    elif cmd == 'buy':
        if name not in shop or name in items: return 'Choose an unowned item from shop.'
        if p['coins']<shop[name]: return 'Insufficient Cowoncy.'
        p['coins']-=shop[name]
        items.append(name)
        return f'Purchased {name}. Automatically equipped.'
    elif cmd == 'inventory': return ', '.join(items) or 'No gear yet. Try shop.'
    elif cmd == 'sell':
        if pets.get(name,0)<2: return 'Only duplicate animals can be sold.'
        pets[name]-=1
        return earn(5*animals[name])
    elif cmd == 'give':
        if not target: return 'Use `owo give @player amount` with a Discord mention.'
        if players.get(target) is p: return 'You cannot transfer Cowoncy to yourself.'
        if len(args)!=2 or not re.fullmatch('[1-9][0-9]{0,8}',args[1]): return 'Use give @player amount.'
        amount=int(args[1])
        if amount>p['coins']: return 'Insufficient Cowoncy.'
        p['coins']-=amount
        other = players.setdefault(target, fresh())
        other['coins']+=amount
        return f'Transferred {amount} Cowoncy to <@{target}>.'
    elif cmd == 'pray':
        if len(args) > 1 or (args and not target):
            return 'Use `owo pray` for yourself or `owo pray @player` for someone else.'
        recipient = players.setdefault(target, fresh()) if target else p
        recipient['rep'] += 1
        who = 'You' if recipient is p else f'<@{target}>'
        result = f"{who} received **+1 reputation**. Total **{recipient['rep']}**."
    elif cmd == 'profile':
        return ('👑 ' if 'crown' in items else '')+f"Level {1+p['xp']//50} · {p['xp']} XP · {p['wins']} wins · {p['rep']} reputation · {len(pets)}/8 species"
    elif cmd == 'leaderboard':
        ranks=sorted(players,key=lambda k:total(players[k]),reverse=True)
        return '\n'.join(f"{i}. <@{k}> · {total(players[k]):,} Cowoncy" for i,k in enumerate(ranks[:10],1))
    else: return 'Use /owo or owo followed by a command.\n'+usage
    p['timers'][cmd]=now+cooldown
    return result

def run(server,user,line,path='trail.db', *, owner_id=None):
    db=sqlite3.connect(path)
    try:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS worlds(id TEXT PRIMARY KEY, data TEXT)')
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT data FROM worlds WHERE id=?',(str(server),)).fetchone()
            players=json.loads(row[0]) if row else {}
            p=players.setdefault(str(user),fresh())
            cmd,*args=(line.lower().split() or ['help'])
            match=re.fullmatch(r'<@!?(\d+)>',args[0]) if args else None
            target = match.group(1) if match else None
            if cmd == 'rank-xp':
                return p['xp']
            if cmd == 'wallet':
                return p['coins'], p.get('bank', 0)
            if cmd in ('deposit', 'withdraw'):
                if len(args)!=1 or not re.fullmatch('[1-9][0-9]{0,8}',args[0]):
                    return f'Use `owo {cmd} 100` with a positive whole amount.'
                amount = int(args[0])
                source, dest = ('coins','bank') if cmd=='deposit' else ('bank','coins')
                p.setdefault('bank',0)
                if p[source] < amount:
                    return 'Insufficient funds in holding.' if source=='coins' else 'Insufficient funds in bank.'
                p[source] -= amount
                p[dest] += amount
                message = (p['coins'],p['bank'])
            elif cmd == 'import-wallet':
                if not owner_id or user != owner_id:
                    return 'Only the configured owner can import a balance.'
                if not target or len(args)!=3 or not all(re.fullmatch('[0-9]{1,9}',x) for x in args[1:]):
                    return 'Select a player and enter whole amounts for holding and bank.'
                holding, bank = map(int,args[1:])
                if holding + bank == 0:
                    return 'Enter a nonzero balance.'
                recipient = players.setdefault(target,fresh())
                if recipient.get('botghost_import'):
                    return 'Already imported for this player in this server. No changes made.'
                recipient['coins'] += holding
                recipient['bank'] = recipient.get('bank',0) + bank
                recipient['botghost_import'] = [holding,bank]
                message = f"Credited <@{target}> once. New total **{total(recipient):,} Cowoncy**."
            elif cmd == 'chat-xp':
                now = int(time.time())
                if p['timers'].get('chat-xp',0)>now:
                    return 0
                p['timers']['chat-xp'] = now+60
                p['xp'] += 5
                message = 5
            elif cmd == 'grant':
                if not owner_id or user != owner_id:
                    return 'Only the configured bot owner can grant Cowoncy.'
                if not target or len(args)!=2 or not re.fullmatch('[1-9][0-9]{0,8}', args[1]):
                    return 'Use `owo owner give @player 10000` with a positive whole amount.'
                amount = int(args[1])
                recipient = players.setdefault(target, fresh())
                recipient['coins'] += amount
                message = f"Added **{amount:,} Cowoncy** to <@{target}>. Balance **{total(recipient):,}**."
            elif cmd == 'cash' and args:
                if not target or len(args)!=1:
                    return 'Use `owo cash @player` with a Discord mention.'
                balance = total(players.get(target, fresh()))
                return f"<@{target}> has **__{balance:,}__ cowoncy** in this server."
            else:
                message=play(p,players,cmd,args,target)
            db.execute('INSERT OR REPLACE INTO worlds VALUES (?,?)',(str(server),json.dumps(players)))
            return message
    finally:
        db.close()

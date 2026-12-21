"""Title lookup for openly licensed recordings. Media URLs come only from catalog metadata."""
import html
import json
import re
from dataclasses import dataclass
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen

AGENT = 'OwO-Discord-Music/1.0 (https://github.com/Senpaispider123/Owo-bot-90)'


@dataclass(frozen=True)
class Recording:
    title: str
    artist: str
    provider: str
    url: str
    fmt: str
    credit: str


def get_json(endpoint, params=None):
    url = endpoint + ('?' + urlencode(params) if params else '')
    with urlopen(Request(url, headers={'User-Agent': AGENT}), timeout=8) as response:
        return json.loads(response.read(3000000))


def words(text):
    return re.findall(r'[^\W_]+', text.casefold())


def matches(query, text):
    terms = words(query)
    tokens = words(text)
    return bool(terms) and (set(terms) <= set(tokens) or ''.join(terms) in ''.join(tokens))


def clean(value):
    return ' '.join(html.unescape(re.sub('<[^>]+>', ' ', str(value))).split())


def commons(query):
    data = get_json('https://commons.wikimedia.org/w/api.php', {
        'action':'query','format':'json','generator':'search','gsrnamespace':6,
        'gsrlimit':6,'gsrsearch':' '.join(words(query))+' filetype:audio',
        'prop':'imageinfo','iiprop':'url|mime|extmetadata|size',
        'iiextmetadatafilter':'LicenseShortName|Artist'})
    out = []
    for page in data.get('query',{}).get('pages',{}).values():
        info = page.get('imageinfo',[{}])[0]
        url = info.get('url','')
        if not url.startswith('https://upload.wikimedia.org/wikipedia/commons/'):
            continue
        fmt = {'application/ogg':'ogg','audio/ogg':'ogg','audio/mpeg':'mp3',
               'audio/wav':'wav','audio/x-wav':'wav','audio/flac':'flac'}.get(info.get('mime'))
        if not fmt or not 0 < float(info.get('duration') or 0) <= 600:
            continue
        meta = info.get('extmetadata',{})
        license_name = clean(meta.get('LicenseShortName',{}).get('value',''))
        if not re.fullmatch(r'Public domain|CC0|CC BY(?:-SA)? [1-4]\.0',license_name):
            continue
        artist = clean(meta.get('Artist',{}).get('value',''))
        title = page['title'].removeprefix('File:').rsplit('.',1)[0]
        if not matches(query,title+' '+artist):
            continue
        credit = f"{license_name} · <https://commons.wikimedia.org/?curid={int(page['pageid'])}>"
        out.append(Recording(title,artist,'Wikimedia Commons',url,fmt,credit))
    return out


def duration(value):
    seconds = 0
    try:
        for part in str(value).split(':'):
            seconds = seconds*60 + float(part)
        return seconds
    except ValueError:
        return 0


def archive(query):
    terms = ' '.join(words(query))
    data = get_json('https://archive.org/advancedsearch.php',{
        'q':f'mediatype:audio AND (title:({terms}) OR creator:({terms})) AND licenseurl:(*creativecommons.org*)',
        'fl[]':'identifier,title,creator,licenseurl','rows':8,'output':'json'})
    checked = 0
    for doc in data.get('response',{}).get('docs',[]):
        item = doc.get('identifier','')
        if not re.fullmatch('[a-zA-Z0-9_][a-zA-Z0-9._-]{0,150}',item):
            continue
        license_url = str(doc.get('licenseurl','')).replace('http://','https://')
        if not re.fullmatch(r'https://creativecommons.org/(publicdomain/(zero|mark)|licenses/by(-sa)?)/[1-4]\.0/?',license_url):
            continue
        artist = clean(doc.get('creator',''))
        title = clean(doc.get('title',''))
        if not matches(query,title+' '+artist):
            continue
        checked += 1
        if checked>2:
            break
        meta = get_json('https://archive.org/metadata/'+item)
        if meta.get('is_dark') or meta.get('metadata',{}).get('access-restricted-item'):
            continue
        files = [f for f in meta.get('files',[]) if f.get('name','').lower().endswith('.mp3')
                 and not f.get('private') and 0 < duration(f.get('length')) <= 600]
        out = []
        for f in files:
            path = f['name']
            if any(piece in ('','.','..') for piece in path.split('/')):
                continue
            label = clean(f.get('title') or (title if len(files)==1 else path[:-4]))
            if len(files)>1 and not matches(query,label+' '+artist):
                continue
            url = f'https://archive.org/download/{item}/'+quote(path)
            credit = f'<https://archive.org/details/{item}> · <{license_url}>'
            out.append(Recording(label,artist,'Internet Archive',url,'mp3',credit))
        if out:
            return out
    return []


def jamendo_url(url):
    return re.fullmatch(r'https://mp3[dl]\.jamendo\.com/(?:download|stream)/track/[0-9]+/mp3[12]?',url)


def jamendo(query):
    data = get_json('https://api.openverse.org/v1/audio/', {
        'q': query, 'source': 'jamendo', 'license': 'by,by-sa,cc0', 'page_size': 15})
    tracks = []
    for row in data.get('results', []):
        title = clean(row.get('title') or '')
        artist = clean(row.get('creator') or '')
        url = row.get('url') or ''
        license_url = (row.get('license_url') or '').replace('http://','https://')
        if (not jamendo_url(url) or row.get('mature') or
                not 0 < (row.get('duration') or 0) <= 600000 or
                not matches(query,title+' '+artist) or
                not re.fullmatch(r'https://creativecommons.org/(publicdomain/zero|licenses/by(-sa)?)/[1-4]\.0/?',license_url)):
            continue
        track_id = url.split('/')[-2]
        credit = f'<https://www.jamendo.com/track/{track_id}> · <{license_url}>'
        tracks.append(Recording(title,artist,'Jamendo via Openverse',url,'mp3',credit))
    return tracks

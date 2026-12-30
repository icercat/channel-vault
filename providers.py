"""URL normalization and official X API discovery (download still uses yt-dlp)."""
import json
import re
from urllib.parse import urlsplit, urlencode
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError

def platform_for(url):
    host=(urlsplit(url).hostname or '').lower()
    if host in ('youtube.com','www.youtube.com','m.youtube.com','youtu.be'):return 'youtube'
    if host in ('twitch.tv','www.twitch.tv','clips.twitch.tv','m.twitch.tv'):return 'twitch'
    if host in ('x.com','www.x.com','twitter.com','www.twitter.com'):return 'twitter'
    if host in ('bilibili.com','www.bilibili.com','space.bilibili.com','live.bilibili.com','b23.tv'):return 'bilibili'
    raise ValueError('支援 YouTube、Twitch、Twitter / X、Bilibili')

def source_url(value):
    u=urlsplit(value.strip())
    if u.scheme!='https' or u.username or u.password or u.port not in (None,443):
        raise ValueError('請使用沒有自訂 port 的 HTTPS 網址')
    platform=platform_for(value)
    p=u.path.rstrip('/')
    if platform=='bilibili':
        if u.hostname=='space.bilibili.com' and re.fullmatch(r'/[1-9][0-9]*(?:(?:/upload)?/video)?',p):
            return platform,'https://space.bilibili.com/'+p.split('/')[1]
        if u.hostname=='live.bilibili.com' and re.fullmatch(r'/(?:blanc/)?[1-9][0-9]*',p):
            return platform,'https://live.bilibili.com/'+p.split('/')[-1]
        raise ValueError('追蹤請提供 Bilibili UP 主空間或直播間網址；單支影片請使用單一連結下載')
    if platform=='youtube':
        p=re.sub(r'/(videos|shorts|streams|featured|live)$','',p)
        if not re.fullmatch(r'/(@[\w.%-]+|channel/UC[\w-]+|c/[\w.%-]+|user/[\w.%-]+)',p):
            raise ValueError('請提供 YouTube 頻道網址')
        return platform,'https://www.youtube.com'+p
    if platform=='twitch':
        p=re.sub(r'/(videos|clips|about|schedule)$','',p)
        if not re.fullmatch(r'/[a-zA-Z0-9_]{2,25}',p) or p.lower() in ('/videos','/directory','/downloads','/settings'):
            raise ValueError('請提供 Twitch 頻道網址')
        return platform,'https://www.twitch.tv'+p.lower()
    p=re.sub(r'/(media|with_replies)$','',p)
    if not re.fullmatch(r'/[a-zA-Z0-9_]{1,15}',p) or p.lower() in ('/home','/i','/explore','/settings'):
        raise ValueError('請提供 Twitter / X 帳號首頁網址')
    return platform,'https://x.com'+p.lower()

def x_request(path,token,params=None):
    url='https://api.x.com/2/'+path
    if params:url+='?'+urlencode(params)
    try:
        with urlopen(Request(url,headers={'Authorization':'Bearer '+token,'User-Agent':'ChannelVault/3'}),timeout=30) as r:
            return json.load(r)
    except HTTPError as exc:
        # Never put credentials or request headers in logs.
        raise RuntimeError(f'X API HTTP {exc.code}；請檢查 token、API 存取權限／額度與限速') from None

def x_posts(username,token,user_id=None,since_id=None,history=False):
    if not token:raise RuntimeError('Twitter 帳號追蹤需要在設定頁提供官方 X API Bearer Token；cookies 供貼文影片下載使用')
    if not user_id:
        response=x_request('users/by/username/'+username,token)
        user_id=response.get('data',{}).get('id')
    if not user_id:raise RuntimeError('X API 找不到此帳號')
    params={'max_results':100,'tweet.fields':'attachments,created_at,entities','expansions':'attachments.media_keys','media.fields':'type,preview_image_url,url'}
    if since_id:params['since_id']=since_id
    seen=set()
    while True:
        result=x_request('users/'+user_id+'/tweets',token,params)
        if result.get('errors') and not result.get('data'):
            raise RuntimeError('X API 未回傳貼文，請檢查 API 存取權限')
        media={m['media_key']:m for m in result.get('includes',{}).get('media',[])}
        posts=[]
        saved_posts=[]
        for tweet in result.get('data') or []:
            attached=[media.get(k,{}) for k in tweet.get('attachments',{}).get('media_keys',[])]
            saved_posts.append({'id':tweet['id'],'author':username,'text':tweet.get('text',''),'date':tweet.get('created_at',''),'url':f"https://x.com/{username}/status/{tweet['id']}",'images':[m['url'] for m in attached if m.get('type')=='photo' and m.get('url')]})
            if any(m.get('type') in ('video','animated_gif') for m in attached):
                posts.append({'id':tweet['id'],'url':f"https://x.com/{username}/status/{tweet['id']}",'title':tweet.get('text','X 影片'),'thumbnail':next((m.get('preview_image_url') for m in attached if m.get('preview_image_url')),None)})
            for link in tweet.get('entities',{}).get('urls',[]):
                url=link.get('expanded_url','')
                if re.fullmatch(r'https://(?:www\.)?(?:x|twitter)\.com/i/broadcasts/[\w]+',url):
                    posts.append({'id':url.rsplit('/',1)[1],'url':url,'title':tweet.get('text','X 直播'),'broadcast':True})
        newest=result.get('meta',{}).get('newest_id')
        yield {'user_id':user_id,'newest_id':newest,'entries':posts,'posts':saved_posts}
        cursor=result.get('meta',{}).get('next_token')
        if not history or not cursor:break
        if cursor in seen:raise RuntimeError('X API 分頁 cursor 重複')
        seen.add(cursor);params['pagination_token']=cursor


def gallery_entries(messages, username, since_id=None):
    """Normalize gallery-dl URL messages into one job per video post."""
    seen=set()
    for message in messages:
        if not isinstance(message,list) or len(message)<3 or message[0]!=3:
            continue
        url,meta=message[1:3]
        if not isinstance(meta,dict):continue
        ident=str(meta.get('tweet_id') or '')
        if not ident.isdigit() or ident in seen:continue
        if since_id and int(ident)<=int(since_id):continue
        if meta.get('extension') not in ('mp4','webm','m3u8') and not ('video.twimg.com/' in url):continue
        seen.add(ident)
        yield {'id':ident,'url':f'https://x.com/{username}/status/{ident}',
               'title':meta.get('content') or meta.get('description') or 'X 影片',
               'thumbnail':meta.get('thumbnail')}


def gallery_posts(messages, username):
    posts={}
    for message in messages:
        if not isinstance(message,list) or not message:continue
        meta=message[-1] if message[0] in (2,3) and len(message)>1 else None
        if not isinstance(meta,dict):continue
        ident=str(meta.get('tweet_id') or '')
        if not ident.isdigit():continue
        author=meta.get('author') or {}
        post=posts.setdefault(ident,{'id':ident,'author':author.get('name',username) if isinstance(author,dict) else username,'text':meta.get('content') or meta.get('description') or '', 'date':str(meta.get('date') or ''),'url':f'https://x.com/{username}/status/{ident}','images':[]})
        if message[0]==3 and meta.get('extension') in ('jpg','jpeg','png','webp') and isinstance(message[1],str):
            if message[1] not in post['images']:post['images'].append(message[1])
    return list(posts.values())


# FxEmbed API v2: https://github.com/FxEmbed/FxEmbed/blob/main/docs/specs/fxtwitter-openapi.json
# Only the public timeline is sent to this service, never an X session or token.
class NoFxRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def fx_request(username,cursor=None):
    if not re.fullmatch(r'[a-zA-Z0-9_]{1,15}',username):
        raise ValueError('Invalid X handle')
    url='https://api.fxtwitter.com/2/profile/'+username+'/statuses'
    if cursor is not None:
        if not isinstance(cursor,str) or not cursor or len(cursor)>8192:
            raise RuntimeError('FxTwitter API returned invalid cursor')
        url+='?'+urlencode({'cursor':cursor})
    try:
        with build_opener(NoFxRedirect).open(Request(url,headers={
                'Accept':'application/json','User-Agent':'ChannelVault/4.4.2'}),timeout=15) as response:
            if response.status!=200:
                raise RuntimeError(f'FxTwitter API HTTP {response.status}')
            if response.headers.get_content_type()!='application/json':
                raise RuntimeError('FxTwitter API did not return JSON')
            data=response.read(8*1024*1024+1)
            if len(data)>8*1024*1024:
                raise RuntimeError('FxTwitter API response too large')
            result=json.loads(data)
    except HTTPError as exc:
        raise RuntimeError(f'FxTwitter API HTTP {exc.code}; retry later or select another X provider') from None
    except (URLError,TimeoutError,OSError,ValueError) as exc:
        raise RuntimeError('FxTwitter API unavailable or invalid JSON') from None
    if not isinstance(result,dict) or result.get('code')!=200 or not isinstance(result.get('results'),list):
        raise RuntimeError('FxTwitter API returned an error or malformed timeline')
    return result

def fx_photo(url):
    if not isinstance(url,str):return None
    try:
        u=urlsplit(url)
        if u.scheme=='https' and u.hostname=='pbs.twimg.com' and u.port in (None,443) and not u.username and not u.password:
            return url
    except ValueError:
        pass
    return None

def fx_posts(username,history=False):
    """Normalize bounded public timelines; reject quotes/reposts by other authors."""
    if not re.fullmatch(r'[a-zA-Z0-9_]{1,15}',username):
        raise ValueError('Invalid X handle')
    username=username.lower()
    seen=set()
    cursors=set()
    posts=[]
    entries=[]
    cursor=None
    # The current API's default page has 20 posts; avoid unbounded deep history.
    for _ in range(5 if history else 1):
        result=fx_request(username,cursor)
        for tweet in result['results'][:100]:
            if not isinstance(tweet,dict) or tweet.get('type')!='status' or tweet.get('provider','twitter')!='twitter':
                continue
            author=tweet.get('author')
            if not isinstance(author,dict) or str(author.get('screen_name','')).casefold()!=username or tweet.get('reposted_by'):
                continue
            ident=tweet.get('id')
            text=tweet.get('text')
            date=tweet.get('created_at')
            if not isinstance(ident,str) or not re.fullmatch(r'[0-9]{1,20}',ident) or ident in seen:
                continue
            if not isinstance(text,str) or not isinstance(date,str) or not date:
                continue
            seen.add(ident)
            url=f'https://x.com/{username}/status/{ident}'
            media=tweet.get('media') if isinstance(tweet.get('media'),dict) else {}
            photos=media.get('photos') if isinstance(media.get('photos'),list) else []
            images=[]
            for photo in photos[:4]:
                src=fx_photo(photo.get('url')) if isinstance(photo,dict) else None
                if src and src not in images:images.append(src)
            posts.append({'id':ident,'author':username,'text':text,'date':date,'url':url,'images':images})
            videos=media.get('videos') if isinstance(media.get('videos'),list) else []
            if any(isinstance(video,dict) for video in videos):
                thumbnail=next((src for video in videos if isinstance(video,dict)
                                for src in [fx_photo(video.get('thumbnail_url'))] if src),None)
                entries.append({'id':ident,'url':url,'title':text or 'X video','thumbnail':thumbnail})
        cursor_info=result.get('cursor') or {}
        if not isinstance(cursor_info,dict):
            raise RuntimeError('FxTwitter API returned invalid cursor')
        cursor=cursor_info.get('bottom')
        if not cursor or not history:break
        if not isinstance(cursor,str) or len(cursor)>8192 or cursor in cursors:
            raise RuntimeError('FxTwitter API returned invalid or repeated cursor')
        cursors.add(cursor)
    if not posts:
        raise RuntimeError('FxTwitter API returned no verified author posts')
    return {'newest_id':max(seen,key=int),'posts':posts,'entries':entries}

import sqlite3, json, time, secrets, hashlib, hmac, os
from dotenv import load_dotenv
load_dotenv()
from pathlib import Path
from flask import Flask, request, jsonify, send_from_directory, session, render_template, redirect, url_for, abort
from urllib.request import urlopen, Request
from urllib.parse import urlencode
app=Flask(__name__)
app.secret_key=os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", MAX_CONTENT_LENGTH=10000)
BASE=Path(__file__).parent
DB=Path(os.environ.get('NAPS_DB_PATH', str(BASE/'naps.db')))
SESS={}
def db():
 c=sqlite3.connect(DB,timeout=10); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c
def password(p,s=None):
 s=s or secrets.token_hex(16); return s+':'+hashlib.pbkdf2_hmac('sha256',p.encode(),s.encode(),300000).hex()
def init():
 with db() as c:
  c.executescript((BASE/'schema.sql').read_text())
  # Set up booking periods. Actual room inventory is entered by staff.
  c.executemany('INSERT OR IGNORE INTO rules VALUES(?,?,?)', [('T1',0,0),('T2',0,0),('T3',0,0)])
  email=os.getenv('ADMIN_EMAIL','').strip().lower()
  pwd=os.getenv('ADMIN_PASSWORD','')
  if email and len(pwd)>=12:
   c.execute('INSERT OR IGNORE INTO users(email,name,hash,role) VALUES(?,?,?,?)',(email,'Accommodation administrator',password(pwd),'admin'))
# Expired holds release capacity automatically on the next request.
def expire(c):
 c.execute("UPDATE bookings SET status='expired' WHERE status='held' AND expires<=?",(time.time(),))
# Count both confirmed reservations and unexpired holds.
def count(c,term,room=None):
 q="SELECT count(*) FROM bookings WHERE term=? AND (status='confirmed' OR (status='held' AND expires>?))"; args=[term,time.time()]
 if room is not None:q+=' AND room_id=?';args.append(room)
 return c.execute(q,args).fetchone()[0]
def log(c,msg):c.execute('INSERT INTO audit(message,created) VALUES(?,?)',(msg,time.time()))
def notify(c,uid,msg):c.execute('INSERT INTO notifications(user_id,message,created) VALUES(?,?,?)',(uid,msg,time.time()))
class Handler:
 def send(self,data,status=200,cookie=None):
  return jsonify(data),status
 def user(self,c):return c.execute('SELECT id,email,name,role FROM users WHERE id=?',(session.get('uid'),)).fetchone()
 def do_GET(self):
  with db() as c:
   u=self.user(c)
   # Public visitors can browse rooms; private data requires login.
   if not u:
    rules=[dict(r) for r in c.execute('SELECT * FROM rules')]; rooms=[dict(r) for r in c.execute('SELECT * FROM rooms')]
    for r in rules:r['used']=count(c,r['term'])
    for r in rooms:r['used']={t['term']:count(c,t['term'],r['id']) for t in rules}
    return self.send(dict(user=None,rooms=rooms,rules=rules,bookings=[],notes=[],audit=[]))
   expire(c); rules=[dict(r) for r in c.execute('SELECT * FROM rules')]; rooms=[dict(r) for r in c.execute('SELECT * FROM rooms')]
   for r in rules:r['used']=count(c,r['term'])
   for r in rooms:r['used']={t['term']:count(c,t['term'],r['id']) for t in rules}
   q='SELECT b.*,r.name room,r.price,u.name student FROM bookings b JOIN rooms r ON r.id=b.room_id JOIN users u ON u.id=b.user_id'; args=[]
   if u['role']=='student':q+=' WHERE b.user_id=?';args=[u['id']]
   bookings=[dict(r) for r in c.execute(q+' ORDER BY b.id DESC',args)]
   notes=[dict(r) for r in c.execute('SELECT message,created FROM notifications WHERE user_id=? ORDER BY id DESC',(u['id'],))]
   audit=[dict(r) for r in c.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 30')] if u['role']=='admin' else []
   return self.send(dict(user=dict(u),rooms=rooms,rules=rules,bookings=bookings,notes=notes,audit=audit))
 def do_POST(self):
  try:
   d=request.get_json(); action=request.view_args['action']
   with db() as c:
    # Reject cross-site writes, including login and registration.
    if request.headers.get('Origin') and request.headers['Origin'] != request.host_url.rstrip('/'):
     return self.send({'error':'Invalid origin'},403)
    if action=='register':
     name=d.get('name','').strip(); email=d.get('email','').strip().lower(); pw=d.get('password','')
     if not name or '@' not in email or len(pw)<12:raise ValueError('Enter a name, valid email and password of at least 12 characters')
     try:c.execute('INSERT INTO users(email,name,hash,role) VALUES(?,?,?,?)',(email,name,password(pw),'student'))
     except sqlite3.IntegrityError:raise ValueError('Email already registered')
     return self.send({'ok':True})
    if action=='login':
     u=c.execute('SELECT * FROM users WHERE email=?',(d.get('email','').strip().lower(),)).fetchone()
     if not u or not hmac.compare_digest(u['hash'],password(d.get('password',''),u['hash'].split(':')[0])):return self.send({'error':'Incorrect email or password'},401)
     # The login portal must match the account role.
     expected=d.get('portal')
     if expected not in ('student','admin') or (expected=='student' and u['role']!='student') or (expected=='admin' and u['role'] not in ('admin','staff')):
      return self.send({'error':'Use the correct student or staff sign-in page'},403)
     session.clear();session['uid']=u['id'];return self.send({'ok':True,'role':u['role']})
    if action=='logout':session.clear();return self.send({'ok':True})
    u=self.user(c)
    if not u:return self.send({'error':'Please sign in'},401)
    if request.headers.get('Origin') and request.headers['Origin'] != request.host_url.rstrip('/'):return self.send({'error':'Invalid origin'},403)
    # SQLite write transaction serialises competing reservation requests.
    c.execute('BEGIN IMMEDIATE');expire(c)
    if action=='hold' and u['role']=='student':
     term=d['term'];r=c.execute('SELECT * FROM rooms WHERE id=?',(d['room'],)).fetchone();rule=c.execute('SELECT * FROM rules WHERE term=?',(term,)).fetchone()
     if not r or not rule or not rule['enabled']:raise ValueError('Booking period is closed or room not found')
     if c.execute("SELECT 1 FROM bookings WHERE user_id=? AND term=? AND status IN ('held','confirmed')",(u['id'],term)).fetchone():raise ValueError('You already have an active booking this trimester')
     if count(c,term)>=rule['capacity']:raise ValueError(f'{term} capacity is full')
     if count(c,term,r['id'])>=r['capacity']:raise ValueError('Room is full')
     ref='NAPS-'+secrets.token_hex(4).upper();c.execute('INSERT INTO bookings(user_id,room_id,term,status,expires,ref) VALUES(?,?,?,?,?,?)',(u['id'],r['id'],term,'held',time.time()+900,ref));log(c,'Hold created '+ref)
    elif action in ('pay','cancel'):
     b=c.execute('SELECT b.*,r.price FROM bookings b JOIN rooms r ON r.id=b.room_id WHERE b.id=?',(d['id'],)).fetchone()
     if not b or (b['user_id']!=u['id'] and u['role'] not in ('admin','staff')):raise ValueError('Booking not found')
     if action=='pay':
      raise ValueError('Use Stripe test checkout; simulated confirmations are disabled')

     else:
      if b['status'] not in ('held','confirmed'):raise ValueError('Booking is not active')
      c.execute("UPDATE bookings SET status='cancelled' WHERE id=?",(b['id'],));notify(c,b['user_id'],'Booking cancelled: '+b['ref']);log(c,'Cancelled '+b['ref'])
    elif action=='rule' and u['role']=='admin':
     cap=int(d['capacity']);term=d['term'];enabled=int(bool(d['enabled']))
     if term not in ('T1','T2','T3') or cap<0 or cap>10000 or cap<count(c,term):raise ValueError('Capacity cannot be below active bookings')
     c.execute('UPDATE rules SET capacity=?,enabled=? WHERE term=?',(cap,enabled,term));log(c,f'{term} rule updated by {u["email"]}')
    elif action=='add-room' and u['role'] in ('admin','staff'):
     name=d['name'].strip(); location=d['location'].strip(); typ=d['type']; price=int(d['price']); cap=int(d['capacity'])
     if not name or not location or typ not in ('Private room','Shared room','Studio') or price<1 or cap<1:raise ValueError('Check room details')
     c.execute('INSERT INTO rooms(name,location,type,price,capacity) VALUES(?,?,?,?,?)',(name,location,typ,price,cap));log(c,'Room added: '+name)
    elif action=='room'  and u['role'] in ('admin','staff'):
     cap=int(d['capacity']);rid=int(d['id'])
     if cap<0 or cap>1000 or any(cap<count(c,t,rid) for t in ('T1','T2','T3')):raise ValueError('Capacity cannot be below active bookings')
     c.execute('UPDATE rooms SET capacity=? WHERE id=?',(cap,rid));log(c,f'Room {rid} capacity updated')
    else:return self.send({'error':'Action not allowed'},403)
   return self.send({'ok':True})
  except (ValueError,KeyError,TypeError) as e:return self.send({'error':str(e)},400)
  except Exception as e:print(e);return self.send({'error':'Server error'},500)
@app.get('/')
def home():return render_template('index.html', page='home')

# Separate sign-in pages and server-protected dashboards.
def current_user():
 with db() as c:return Handler().user(c)

@app.get('/student/login')
def student_login():return render_template('auth.html', page='student-login')
@app.get('/student/register')
def student_register():return render_template('auth.html', page='student-register')
@app.get('/admin/login')
def admin_login():return render_template('auth.html', page='admin-login')
@app.get('/student/dashboard')
def student_dashboard():
 u=current_user()
 if not u:return redirect(url_for('student_login'))
 if u['role']!='student':abort(403)
 return render_template('dashboard.html',page='student-dashboard',user=u)
@app.get('/admin/dashboard')
def admin_dashboard():
 u=current_user()
 if not u:return redirect(url_for('admin_login'))
 if u['role'] not in ('admin','staff'):abort(403)
 return render_template('dashboard.html',page='admin-dashboard',user=u)

@app.get('/api/state')
def state():return Handler().do_GET()
@app.post('/api/<action>')
def action(action):return Handler().do_POST()
def stripe_call(path, fields=None):
 key=os.getenv('STRIPE_SECRET_KEY','')
 if not key.startswith('sk_test_'):raise ValueError('A Stripe test secret key is required')
 req=Request('https://api.stripe.com/v1/'+path,data=urlencode(fields).encode() if fields is not None else None,headers={'Authorization':'Bearer '+key})
 with urlopen(req,timeout=15) as r:return json.load(r)
@app.post('/api/checkout')
def checkout():
 uid=session.get('uid')
 if not uid:return jsonify(error='Sign in'),401
 if request.headers.get('Origin') != request.host_url.rstrip('/'):return jsonify(error='Invalid origin'),403
 with db() as c:
  b=c.execute("SELECT b.*,r.price FROM bookings b JOIN rooms r ON r.id=b.room_id WHERE b.id=? AND b.user_id=? AND b.status='held' AND b.expires>?",(request.json.get('id'),uid,time.time())).fetchone()
 if not b:return jsonify(error='No active hold'),400
 try:
  origin=request.host_url.rstrip('/')
  result=stripe_call('checkout/sessions',{'mode':'payment','success_url':origin+'/payment-return?session_id={CHECKOUT_SESSION_ID}','cancel_url':origin+'/', 'client_reference_id':str(b['id']),'metadata[user_id]':str(uid),'line_items[0][price_data][currency]':'aud','line_items[0][price_data][unit_amount]':str(b['price']*100),'line_items[0][price_data][product_data][name]':'NAPS accommodation test reservation','line_items[0][quantity]':'1'})
  return jsonify(url=result['url'])
 except Exception:return jsonify(error='Stripe test checkout unavailable'),502
@app.get('/payment-return')
def payment_return():
 uid=session.get('uid')
 if not uid:return 'Please sign in first.',401
 try:
  sid=request.args.get('session_id','')
  if not sid.startswith('cs_test_') or not sid.replace('_','').isalnum():raise ValueError()
  result=stripe_call('checkout/sessions/'+sid)
  if result.get('payment_status')!='paid' or result.get('livemode') or result.get('metadata',{}).get('user_id')!=str(uid):raise ValueError()
  with db() as c:
   c.execute('BEGIN IMMEDIATE');expire(c)
   b=c.execute('SELECT b.*,r.price FROM bookings b JOIN rooms r ON r.id=b.room_id WHERE b.id=? AND b.user_id=?',(result['client_reference_id'],uid)).fetchone()
   if not b or result.get('amount_total')!=b['price']*100 or result.get('currency')!='aud':raise ValueError()
   if b['status']=='confirmed':return '<p>Already confirmed. <a href="/">Return to portal</a></p>'
   if b['status']!='held':return 'Hold expired. Test payment cannot confirm this booking. No real money was charged.',409
   c.execute("UPDATE bookings SET status='confirmed' WHERE id=?",(b['id'],));c.execute('INSERT INTO payments(booking_id,amount,status) VALUES(?,?,?)',(b['id'],b['price'],'stripe_test_success'));notify(c,uid,'Booking confirmed: '+b['ref']);log(c,'Stripe test payment confirmed '+b['ref'])
  return '<p>Test payment verified and booking confirmed. <a href="/">Return to portal</a></p>'
 except Exception:return 'Unable to verify test payment.',400
@app.get('/api/services')
def services():
 if not session.get('uid'):return jsonify(error='Sign in'),401
 return jsonify(maps_key=os.getenv('GOOGLE_MAPS_KEY',''),weather_enabled=bool(os.getenv('OPENWEATHER_KEY')),email_enabled=bool(os.getenv('RESEND_API_KEY')),payment_enabled=bool(os.getenv('STRIPE_SECRET_KEY')))
@app.post('/api/email-test')
def email_test():
 if request.headers.get('Origin') and request.headers['Origin'] != request.host_url.rstrip('/'):return jsonify(error='Invalid origin'),403
 if not session.get('uid'):return jsonify(error='Sign in'),401
 key=os.getenv('RESEND_API_KEY'); sender=os.getenv('EMAIL_FROM'); recipient=os.getenv('DEMO_EMAIL_TO')
 if not all((key,sender,recipient)):return jsonify(error='Email API not configured'),503
 with db() as c:
  b=c.execute("SELECT ref FROM bookings WHERE user_id=? AND status='confirmed' ORDER BY id DESC LIMIT 1",(session['uid'],)).fetchone()
 if not b:return jsonify(error='Confirm a booking first'),400
 try:
  req=Request('https://api.resend.com/emails',data=json.dumps({'from':sender,'to':[recipient],'subject':'NAPS booking confirmation','text':'Confirmed booking: '+b['ref']}).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'},method='POST')
  with urlopen(req,timeout=10) as r:json.load(r)
  return jsonify(ok=True)
 except Exception:return jsonify(error='Email provider rejected the request'),502
@app.get('/api/weather')
def weather():
 if not session.get('uid'):return jsonify(error='Sign in'),401
 key=os.getenv('OPENWEATHER_KEY')
 if not key:return jsonify(error='Weather API not configured'),503
 try:
  with urlopen('https://api.openweathermap.org/data/2.5/weather?'+urlencode(dict(q='Sydney,AU',appid=key,units='metric')),timeout=8) as r: data=json.load(r)
  return jsonify(temp=data['main']['temp'],description=data['weather'][0]['description'])
 except Exception:return jsonify(error='Weather service unavailable'),502
# Initialise the database before serving requests.
init()
if __name__=='__main__':app.run(host='127.0.0.1',port=8000)

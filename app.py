import os
import requests
import json
from flask import Flask, render_template, redirect, url_for, session, request
from flask_sqlalchemy import SQLAlchemy
from dotenv import load_dotenv

import spotipy
from spotipy.oauth2 import SpotifyOAuth

# .env ファイルから環境変数をロード
load_dotenv()

# --- 設定 ---
app = Flask(__name__)
# FLASK_SECRET_KEYは.envから読み込まれます
app.config['SECRET_KEY'] = os.environ.get("FLASK_SECRET_KEY", "default_insecure_key") 
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///users.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# 🌟 修正点: 変数名を SPOTIPY_ で統一 🌟
SPOTIPY_CLIENT_ID = os.environ.get("SPOTIPY_CLIENT_ID")
SPOTIPY_CLIENT_SECRET = os.environ.get("SPOTIPY_CLIENT_SECRET")
# ポート8000を使用するように設定（.envファイルと整合性を取る）
SPOTIPY_REDIRECT_URI = os.environ.get("SPOTIPY_REDIRECT_URI", "http://127.0.0.1:8000/callback")
SPOTIPY_SCOPES = "user-read-private user-read-email user-top-read"

# --- データベースモデル ---
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    spotify_id = db.Column(db.String(64), unique=True, nullable=False)
    access_token_info = db.Column(db.Text, nullable=False) 

# --- ヘルパー関数 ---

def create_spotify_oauth():
    """SpotifyOAuthオブジェクトを生成する"""
    return SpotifyOAuth(
        # 🌟 修正点: 引数名を修正後の変数名に変更 🌟
        client_id=SPOTIPY_CLIENT_ID,
        client_secret=SPOTIPY_CLIENT_SECRET,
        redirect_uri=SPOTIPY_REDIRECT_URI,
        scope=SPOTIPY_SCOPES
    )

def get_weather_data(city="Nagoya"):
    """固定の都市の天気データを取得する（ダミーとして使用）"""
    WEATHER_API_KEY = os.environ.get("WEATHER_API_KEY")
    return {
        "city": city,
        "temp": 15,
        "description": "晴れ時々曇り",
        "last_updated": "現在"
    }

# データベーステーブル作成コマンド
@app.cli.command('init-db')
def create_tables():
    """データベーステーブルを作成するコマンド"""
    with app.app_context():
        db.create_all()
        print("データベーステーブルが作成されました。")

# --- ルーティング ---

@app.route('/')
def index():
    if 'spotify_id' not in session:
        return render_template('login.html')
    
    return redirect(url_for('dashboard'))

@app.route('/login')
def login():
    sp_oauth = create_spotify_oauth()
    auth_url = sp_oauth.get_authorize_url()
    return redirect(auth_url)

@app.route('/callback')
def callback():
    sp_oauth = create_spotify_oauth()
    session.clear()
    code = request.args.get('code')
    
    try:
        token_info = sp_oauth.get_access_token(code)
    except:
        return redirect(url_for('index'))
    
    sp = spotipy.Spotify(auth=token_info['access_token'])
    user_info = sp.current_user()
    
    spotify_id = user_info['id']
    
    # データベースにユーザー情報を保存または更新
    user = User.query.filter_by(spotify_id=spotify_id).first()
    if user is None:
        user = User(spotify_id=spotify_id, access_token_info=json.dumps(token_info))
        db.session.add(user)
    else:
        user.access_token_info = json.dumps(token_info)
        
    db.session.commit()
    
    session['spotify_id'] = spotify_id
    
    return redirect(url_for('dashboard'))


@app.route('/dashboard')
def dashboard():
    if 'spotify_id' not in session:
        return redirect(url_for('index'))
    
    spotify_id = session['spotify_id']
    user = User.query.filter_by(spotify_id=spotify_id).first()
    
    if user is None:
        return redirect(url_for('logout'))
        
    token_info = json.loads(user.access_token_info)
    
    # トークンの有効期限を確認・更新
    sp_oauth = create_spotify_oauth()
    if sp_oauth.is_token_expired(token_info):
        # トークンが期限切れならリフレッシュ
        try:
            token_info = sp_oauth.refresh_access_token(token_info['refresh_token'])
            user.access_token_info = json.dumps(token_info)
            db.session.commit()
        except:
            # リフレッシュ失敗時はログアウトへ
            return redirect(url_for('logout'))

    # Spotifyクライアントを初期化
    sp = spotipy.Spotify(auth=token_info['access_token'])
    
    # --- データの取得 ---
    
    # 1. Spotifyデータ
    try:
        top_tracks = sp.current_user_top_tracks(limit=10, time_range='medium_term')
    except:
        return redirect(url_for('logout'))
        
    spotify_data = {
        "user_display_name": sp.current_user()['display_name'],
        "tracks": [
            {
                "name": track['name'],
                "artist": track['artists'][0]['name'],
                "url": track['external_urls']['spotify']
            }
            for track in top_tracks['items']
        ]
    }
    
    # 2. 天気データ
    weather_data = get_weather_data()
    
    return render_template('dashboard.html', 
                           spotify_data=spotify_data, 
                           weather_data=weather_data)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))


if __name__ == '__main__':
    # 外部からのアクセスを許可し、ポート8000で実行
    app.run(host='0.0.0.0', port=8000, debug=True)
import pathlib
import tkinter as tk
from tkinter import ttk
import spotipy
import json
import random
import typing as t

import requests

class TokenGetter():
    _url: str
    _headers: dict[str, str]

    def get_token(self) -> str:
        resp = requests.get(
            self._url,
            headers=self._headers,
            )
        # TODO: handle 401 response, prompt user for new token details
        data = resp.json()
        return data["access_token"]
    
    def update_request(self, url: str, headers: dict[str, str]):
        self._url = url
        self._headers = headers

    def update_from_node_fetch(self, jsfetch: str):
        url_part, options_part = jsfetch.split(',', 1)
        # This is to trim the fetch(" and the "
        self._url = url_part[7:-1]
        # Trim the );
        options = json.loads(options_part.rstrip().rstrip(');'))
        self._headers = options["headers"]

    
    def update_from_curl(self, curl: str):
        raise NotImplementedError()


class App():
    _playlist_name: str = ""
    _tracks: list
    _queue: list
    _user_map: dict[str, str] = {}
    _app_state = {}
    
    def __init__(self, token_getter: TokenGetter):
        self._token_getter = token_getter
        self._sp = spotipy.Spotify()
        
        if pathlib.Path('cached_info.json').is_file():
            with open('cached_info.json', 'r') as f:
                self._user_map = json.load(f).get("users_map", {})

        if pathlib.Path('app_state.json').is_file():
            with open('app_state.json', 'r') as f:
                self._app_state = json.load(f)
        
        if self._app_state.get("token_request"):
            token_getter.update_request(**self._app_state["token_request"])
        
            if self._app_state.get("playlist_uri"):
                self.fetch_playlist(self._app_state["playlist_uri"])

    def call_spotify_api(self, method: str, *args, **kwargs) -> t.Union[t.Any, None]:
        func = getattr(self._sp, method)
        try:
            return func(*args, **kwargs)
        except spotipy.exceptions.SpotifyException as e:
            if int(e.http_status) == 401:
                self.refresh_auth()
                return func(*args, **kwargs)
            else:
                raise e

    def fetch_playlist(self, playlist_id: str):
        self._app_state["playlist_uri"] = playlist_id
        playlist = self.call_spotify_api("playlist", playlist_id)
        if playlist is None:
            # TODO display error
            return
        self._playlist_name = playlist["name"]
        tracks: list = [*playlist["tracks"]["items"]]
        results = playlist["tracks"]
        while results and results["next"]:
            results = self.call_spotify_api("next", results)
            if results:
                tracks.extend(results["items"])
        self._tracks = tracks

    def get_user_name(self, user_id: str):
        if user_id not in self._user_map:
            # Fetch and update map
            user = self.call_spotify_api("user", user_id)
            self._user_map[user_id] = user["display_name"] if user else "ERROR FETCHING NAME"
        return self._user_map[user_id]
    
    def save_cached_info(self):
        with open('cached_info.json', 'w') as f:
            json.dump({"users_map": self._user_map}, f)

    def save_app_state(self):
        with open('app_state.json', 'w') as f:
            json.dump(self._app_state, f)

    def shuffle(self, tracks_balance: int = 0):
        if tracks_balance:
            tracks_per_user = {}
            for track in self._tracks:
                tracks_per_user.setdefault(track["added_by"]["id"], []).append(track)
            balance_part = []
            remainder_part = []
            for tracks in tracks_per_user.values():
                if len(tracks) > tracks_balance:
                    random.shuffle(tracks)
                    balance_part.extend(tracks[:tracks_balance])
                    remainder_part.extend(tracks[tracks_balance:])
                else:
                    balance_part.extend(tracks)
            random.shuffle(balance_part)
            random.shuffle(remainder_part)
            self._queue = balance_part + remainder_part
        else:
            self._queue = [*self._tracks]
            random.shuffle(self._queue)

    def run(self):
        root = tk.Tk()
        frm = ttk.Frame(root, padding=10)
        frm.grid()
        cfg_frm = ttk.Frame(frm, padding=10)
        cfg_frm.grid(column=0, row=0)
        ctrl_frm = ttk.Frame(frm, padding=10)
        ctrl_frm.grid(column=1, row=0)
        # playlist details
        playlist_info = tk.StringVar(root, self._playlist_name or "Load a playlist to get started")
        ttk.Label(ctrl_frm, textvariable=playlist_info).grid(column=1, columnspan=3, row=0)

        # Song details
        detail_frm = ttk.Frame(ctrl_frm, padding=10)
        detail_frm.grid(row=1, column=0, columnspan=3, rowspan=2)
        song_str = tk.StringVar(root, "???")
        ttk.Label(detail_frm, textvariable=song_str, font=("Helvetica", 12, "bold")).grid(row=0, column=0)
        artist_str = tk.StringVar(root, "???")
        ttk.Label(detail_frm, textvariable=artist_str).grid(row=1, column=0)
        adder_str = tk.StringVar(root, "Added by ???")
        ttk.Label(detail_frm, textvariable=adder_str).grid(row=2, column=0)

        # Song controls
        playback_idx = tk.IntVar(root, 0)
        def reveal_song():
            trk = self._queue[playback_idx.get()]
            song_str.set(trk["track"]["name"])
            artist_str.set(', '.join(a["name"] for a in trk["track"]["artists"]))
            adder_str.set(f'Added by {self.get_user_name(trk["added_by"]["id"])}')
        ttk.Button(ctrl_frm, text='Reveal', command=reveal_song).grid(row=1, column=3)

        playback_str = tk.StringVar(root, 'Play')
        def toggle_playback():
            if playback_str.get() == 'Play':
                self.call_spotify_api("start_playback")
                playback_str.set('Pause')
            else:
                self.call_spotify_api("pause_playback")
                playback_str.set('Play')
        ttk.Button(ctrl_frm, textvariable=playback_str, command=toggle_playback).grid(row=1, column=4)

        def change_song(direction: t.Literal[-1, 1]):
            playback_idx.set(playback_idx.get() + direction)
            song_str.set("???")
            artist_str.set("???")
            adder_str.set(f'Added by ???')
            self.call_spotify_api("start_playback", uris=[self._queue[playback_idx.get()]["track"]["uri"]])
            playback_str.set("Pause")
        ttk.Button(ctrl_frm, text="Prev", command=lambda: change_song(-1)).grid(row=2, column=3)
        ttk.Button(ctrl_frm, text="Next", command=lambda: change_song(+1)).grid(row=2, column=4)


        # Token update
        token_txt = tk.Text(cfg_frm, height=3, width=25)
        token_txt.grid(column=0, row=0)
        def update_fetch():
            self._token_getter.update_from_node_fetch(token_txt.get("1.0", tk.END))
            # TODO: this should probably be a method on the token getter to provide the dict
            self._app_state["token_request"] = {
                "url": self._token_getter._url,
                "headers": self._token_getter._headers,
            }
            token_txt.delete('1.0', tk.END)
        ttk.Button(cfg_frm, text="Update fetch", command=update_fetch).grid(column=1, row=0)

        # Playlist update
        listid_ent = ttk.Entry(cfg_frm, width=22)
        listid_ent.grid(column=0, row=1)
        def update_playlist():
            playlist_id = listid_ent.get()
            listid_ent.delete(0, tk.END)
            self.fetch_playlist(playlist_id)
            playlist_info.set(f"{self._playlist_name} ({len(self._tracks)} tracks)")
        ttk.Button(cfg_frm, text="Update playlist", command=update_playlist).grid(column=1, row=1)

        # Playlist shuffle
        shuffle_ent = ttk.Entry(cfg_frm, width=22)
        shuffle_ent.grid(column=0, row=2)
        def shuffle_playlist():
            try:
                shuffle_size = int(shuffle_ent.get())
            except ValueError:
                shuffle_size = 0
            self.shuffle(shuffle_size)
            shuffle_ent.delete(0, tk.END)
        ttk.Button(cfg_frm, text='Shuffle', command=shuffle_playlist).grid(column=1, row=2)

        # run app
        root.mainloop()

        # Cleanup
        self.save_cached_info()
        self.save_app_state()

    def refresh_auth(self):
        self._sp.set_auth(self._token_getter.get_token())

    def set_playlist(self, playlist: str):
        self._playlist_id = playlist


if __name__ == "__main__":
    app = App(TokenGetter())
    app.run()
import datetime
import os
import gspread
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials
from streamlit_calendar import calendar
from streamlit_local_storage import LocalStorage

st.set_page_config(page_title="研究室 装置予約システム(Matsuba Gani)", layout="wide")

# ★ここを現在のスプレッドシートIDに書き換えてください
SPREADSHEET_ID = "1EUxOVUCyyyxUrPuZLzMkw7tWLFzzoaRaaLUivT5-6nw"
SHEET_NAME = "reservations"

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

# 装置リスト（この順番が選択欄・カレンダー縦軸のすべてで統一されます）
EQUIPMENT = {
    "Fluorolog (Ex, Em, Lifetime)": {"category": "発光・寿命", "color": "#1f77b4"},
    "FP-6300 (QY, Phos)": {"category": "発光・寿命", "color": "#2ca02c"},
    "FP-8550 (Ex, Em, Phos)": {"category": "発光・寿命", "color": "#17becf"},
    "Nd:YAG Laser (Lifetime)": {"category": "発光・寿命", "color": "#d62728"},
    "Cryostat (Red)": {"category": "温度制御", "color": "#e31a1c"},
    "Cryostat (Blue)": {"category": "温度制御", "color": "#0066cc"},
    "RF-6000 (Ex, Em)": {"category": "分光", "color": "#ff7f0e"},
    "V-670 (Abs)": {"category": "分光", "color": "#bcbd22"},
    "FT-IR 4600": {"category": "分光", "color": "#7f7f7f"},
    "DLS": {"category": "物性", "color": "#e377c2"},
    "Force Tensiometer K20": {"category": "物性", "color": "#393b79"},
    "GC": {"category": "分析", "color": "#637939"},
    "HPLC": {"category": "分析", "color": "#8c6d31"},
    "Streak Camera": {"category": "発光・寿命", "color": "#9467bd"},
    "PMA-12 (Em)": {"category": "発光・寿命", "color": "#8c564b"},
    "Glovebox": {"category": "設備", "color": "#5254a3"},
}

COLUMNS = [
    "id",
    "equipment",
    "user",
    "date",
    "start_time",
    "end_date",
    "end_time",
    "note",
    "color",
    "email",
    "notified",
]

USER_COLORS = [
    "#00e600", "#ff9900", "#000080", "#ffffff",
    "#e6194b", "#3cb44b", "#4363d8", "#f58231",
    "#911eb4", "#46f0f0", "#f032e6", "#bcf60c",
]


def get_default_user_color(name: str) -> str:
    """氏名からデフォルトの色を割り当てる"""
    if not name.strip():
        return "#3788d8"
    idx = sum(ord(c) for c in name.strip()) % len(USER_COLORS)
    return USER_COLORS[idx]


def get_text_color(bg_hex: str) -> str:
    """背景色の明るさに応じて文字色（白 or 黒）を自動判定する"""
    try:
        h = bg_hex.lstrip("#")
        if len(h) != 6:
            return "#000000"
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        brightness = (r * 299 + g * 587 + b * 114) / 1000
        return "#000000" if brightness > 135 else "#ffffff"
    except Exception:
        return "#000000"


def to_datetime(date_str: str, time_str: str) -> datetime.datetime:
    return datetime.datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")


@st.cache_resource
def get_worksheet():
    """Googleスプレッドシートへの接続を確立する（ローカルとクラウド両対応）"""
    if os.path.exists("credentials.json"):
        creds = Credentials.from_service_account_file(
            "credentials.json", scopes=SCOPES
        )
    else:
        try:
            if "gcp_service_account" in st.secrets:
                creds = Credentials.from_service_account_info(
                    st.secrets["gcp_service_account"], scopes=SCOPES
                )
            else:
                raise KeyError
        except Exception:
            st.error("認証キー（credentials.json または Streamlit Secrets）が見つかりません。")
            st.stop()

    client = gspread.authorize(creds)
    spreadsheet = client.open_by_key(SPREADSHEET_ID)
    return spreadsheet.worksheet(SHEET_NAME)


def load_data() -> pd.DataFrame:
    ws = get_worksheet()
    records = ws.get_all_records()
    if not records:
        return pd.DataFrame(columns=COLUMNS)
    df = pd.DataFrame(records)

    # 既存データ互換：不足している列があれば補完
    for col in COLUMNS:
        if col not in df.columns:
            df[col] = ""

    str_cols = [
        "equipment",
        "user",
        "date",
        "start_time",
        "end_date",
        "end_time",
        "note",
        "color",
        "email",
        "notified",
    ]
    for col in str_cols:
        df[col] = df[col].astype(str).str.strip()

    # end_date が空欄の既存行は date と同じにする
    df.loc[df["end_date"] == "", "end_date"] = df["date"]
    # color が空欄の既存行は氏名から自動割り当て
    df.loc[df["color"] == "", "color"] = df["user"].apply(get_default_user_color)

    df["id"] = pd.to_numeric(df["id"], errors="coerce").fillna(0).astype(int)
    return df[COLUMNS]


def add_reservations(new_rows: list[dict]) -> None:
    ws = get_worksheet()
    values = [[row[col] for col in COLUMNS] for row in new_rows]
    ws.append_rows(values)


def update_reservation(edit_id: int, updated_row: dict) -> None:
    ws = get_worksheet()
    cell = ws.find(str(edit_id), in_column=1)
    if cell:
        row_values = [updated_row[col] for col in COLUMNS]
        ws.update(f"A{cell.row}:K{cell.row}", [row_values])


def delete_reservation(del_id: int) -> None:
    ws = get_worksheet()
    cell = ws.find(str(del_id), in_column=1)
    if cell:
        ws.delete_rows(cell.row)


def has_conflict(
    df: pd.DataFrame,
    equipment: str,
    start_dt: datetime.datetime,
    end_dt: datetime.datetime,
) -> bool:
    if df.empty:
        return False
    same_eq = df[df["equipment"] == equipment]
    for _, row in same_eq.iterrows():
        try:
            r_start = to_datetime(row["date"], row["start_time"])
            r_end = to_datetime(row["end_date"], row["end_time"])
            if start_dt < r_end and end_dt > r_start:
                return True
        except ValueError:
            continue
    return False


st.title("研究室 装置予約システム")

# 最新データの読み込み
df = load_data()
eq_keys = list(EQUIPMENT.keys())

# ブラウザのlocalStorageを初期化（端末ごとの設定保存用）
localS = LocalStorage()
saved_user = localS.getItem("lab_reserve_user") or ""
saved_note = localS.getItem("lab_reserve_note") or ""
saved_color = localS.getItem("lab_reserve_color") or ""
saved_email = localS.getItem("lab_reserve_email") or ""

# --- サイドバー：新規予約フォーム ---
with st.sidebar:
    st.header("新規予約")
    eq_names = st.multiselect("装置（複数選択可）", eq_keys)
    user_name = st.text_input("氏名", value=saved_user, placeholder="例：先端　三郎")

    c_sd, c_st = st.columns(2)
    with c_sd:
        start_date = st.date_input("開始日", datetime.date.today())
    with c_st:
        start_time = st.time_input("開始時刻", datetime.time(10, 0), step=900)

    c_ed, c_et = st.columns(2)
    with c_ed:
        end_date = st.date_input("終了日", datetime.date.today())
    with c_et:
        end_time = st.time_input("終了時刻", datetime.time(12, 0), step=900)

    default_color = saved_color if saved_color.startswith("#") else get_default_user_color(user_name)
    res_color = st.color_picker("予約バーの色", value=default_color)
    note = st.text_input("メモ・サンプル名など（任意）", value=saved_note)
    user_email = st.text_input(
        "通知用メール（任意）",
        value=saved_email,
        placeholder="例：xxx@elms.hokudai.ac.jp",
    )

    # 端末への保存・消去ボタン
    c_save, c_clear = st.columns(2)
    with c_save:
        if st.button("この端末に記憶", use_container_width=True):
            localS.setItem("lab_reserve_user", user_name.strip(), key="save_user")
            localS.setItem("lab_reserve_note", note.strip(), key="save_note")
            localS.setItem("lab_reserve_color", res_color, key="save_color")
            localS.setItem("lab_reserve_email", user_email.strip(), key="save_email")
            st.toast("氏名・メモ・色・メールをこの端末に保存しました！")
    with c_clear:
        if st.button("記憶を消去", use_container_width=True):
            localS.deleteAll()
            st.toast("この端末の保存設定を消去しました。")
            st.rerun()

    st.divider()

    # 予約登録ボタン
    if st.button("予約を登録する", type="primary", use_container_width=True):
        start_dt = datetime.datetime.combine(start_date, start_time)
        end_dt = datetime.datetime.combine(end_date, end_time)

        if not eq_names:
            st.error("装置を1つ以上選択してください。")
        elif not user_name.strip():
            st.error("氏名を入力してください。")
        elif start_dt >= end_dt:
            st.error("終了日時は開始日時より後に設定してください。")
        else:
            conflicts = [eq for eq in eq_names if has_conflict(df, eq, start_dt, end_dt)]
            if conflicts:
                st.error(f"【重複】以下の装置はその時間帯にすでに予約があります：{', '.join(conflicts)}")
            else:
                base_id = int(df["id"].max()) + 1 if not df.empty else 1
                new_rows = []
                for idx, eq in enumerate(eq_names):
                    new_rows.append(
                        {
                            "id": base_id + idx,
                            "equipment": eq,
                            "user": user_name.strip(),
                            "date": start_date.strftime("%Y-%m-%d"),
                            "start_time": start_time.strftime("%H:%M"),
                            "end_date": end_date.strftime("%Y-%m-%d"),
                            "end_time": end_time.strftime("%H:%M"),
                            "note": note.strip(),
                            "color": res_color,
                            "email": user_email.strip(),
                            "notified": "",
                        }
                    )
                add_reservations(new_rows)
                st.success(f"{len(eq_names)}台の予約を登録しました。")
                st.rerun()

# --- メイン画面：表示設定・絞り込み・更新ボタン ---
c_date, c_filter, c_reload = st.columns([1, 2.5, 0.8])
with c_date:
    selected_date = st.date_input("カレンダーの表示基準日", datetime.date.today())
with c_filter:
    filter_eq = st.multiselect(
        "表示する装置を絞り込む（未選択で全表示）",
        options=eq_keys,
    )
with c_reload:
    st.write("")
    st.write("")
    if st.button("🔄 最新に更新", use_container_width=True):
        st.rerun()

target_eqs = [eq for eq in eq_keys if not filter_eq or eq in filter_eq]
view_df = df[df["equipment"].isin(target_eqs)] if not df.empty else df

# 縦軸
resources = [
    {"id": eq, "title": eq, "order": idx}
    for idx, eq in enumerate(target_eqs)
]

# 横軸のイベントデータ
events = []
if not view_df.empty:
    for _, row in view_df.iterrows():
        bg_color = row["color"] if row["color"].startswith("#") else get_default_user_color(row["user"])
        text_color = get_text_color(bg_color)
        title = row["user"]
        if row["note"].strip():
            title += f" | {row['note']}"
        events.append(
            {
                "id": str(row["id"]),
                "resourceId": row["equipment"],
                "title": title,
                "start": f"{row['date']}T{row['start_time']}:00",
                "end": f"{row['end_date']}T{row['end_time']}:00",
                "backgroundColor": bg_color,
                "borderColor": "#000000",
                "textColor": text_color,
                "extendedProps": {
                    "res_id": int(row["id"]),
                    "equipment": row["equipment"],
                    "user": row["user"],
                    "note": row["note"],
                    "start_label": f"{row['date']} {row['start_time']}",
                    "end_label": f"{row['end_date']} {row['end_time']}",
                },
            }
        )

calendar_options = {
    "initialView": "resourceTimelineDay",
    "initialDate": selected_date.strftime("%Y-%m-%d"),
    "locale": "ja",
    "slotMinTime": "00:00:00",
    "slotMaxTime": "24:00:00",
    "slotDuration": "00:30:00",
    "slotLabelInterval": "01:00:00",
    "eventMinWidth": 5,  # 短い予約が勝手に引き伸ばされるのを防ぐ
    "resourceAreaWidth": "240px",
    "resourceAreaHeaderContent": "装置名",
    "resourceOrder": "order",  # 装置の並び順を辞書通りに固定
    "headerToolbar": {
        "left": "prev,next today",
        "center": "title",
        "right": "resourceTimelineDay,resourceTimelineWeek",
    },
    "height": 680,
    "nowIndicator": True,
    "resources": resources,
}

cal_state = calendar(events=events, options=calendar_options)

# --- カレンダー上の予約をクリックした時の詳細表示 ---
clicked_id = None
if cal_state and cal_state.get("eventClick"):
    evt = cal_state["eventClick"]["event"]
    props = evt.get("extendedProps", {})
    clicked_id = props.get("res_id")
    st.info(
        f"**選択中の予約（ID:{clicked_id}）**｜"
        f"装置: **{props.get('equipment')}** ｜"
        f"予約者: **{props.get('user')}** ｜"
        f"時間: **{props.get('start_label')} ～ {props.get('end_label')}** ｜"
        f"メモ: {props.get('note') or 'なし'}"
    )

# --- 予約一覧と削除・変更 ---
st.subheader("予約一覧・変更・キャンセル")
if view_df.empty:
    st.info("まだ予約はありません。左のサイドバーから登録してみてください。")
else:
    show_scope = st.radio(
        "一覧の表示範囲",
        ["今日以降の予約のみ", "表示基準日（カレンダー）の前後7日間", "すべての予約（過去含む）"],
        horizontal=True,
    )

    today_str = datetime.date.today().strftime("%Y-%m-%d")
    if show_scope == "今日以降の予約のみ":
        list_df = view_df[view_df["end_date"] >= today_str]
    elif show_scope == "表示基準日（カレンダー）の前後7日間":
        s_lim = (selected_date - datetime.timedelta(days=7)).strftime("%Y-%m-%d")
        e_lim = (selected_date + datetime.timedelta(days=7)).strftime("%Y-%m-%d")
        list_df = view_df[(view_df["end_date"] >= s_lim) & (view_df["date"] <= e_lim)]
    else:
        list_df = view_df

    display_df = list_df.sort_values(by=["date", "start_time"])
    if display_df.empty:
        st.info("この表示範囲に該当する予約はありません。")
    else:
        # 一覧表では通知用のメールアドレス・送信フラグを隠して表示
        st.dataframe(
            display_df.drop(columns=["email", "notified"], errors="ignore"),
            use_container_width=True,
            hide_index=True,
        )

        id_options = display_df["id"].tolist()
        default_idx = id_options.index(clicked_id) if clicked_id in id_options else 0

        del_id = st.selectbox(
            "削除・変更する予約IDを選択（カレンダーのバーをクリックしても自動選択されます）",
            options=id_options,
            index=default_idx,
            format_func=lambda i: (
                f"ID:{i} | "
                f"{display_df.loc[display_df['id'] == i, 'date'].values[0]} "
                f"{display_df.loc[display_df['id'] == i, 'start_time'].values[0]}–"
                f"{display_df.loc[display_df['id'] == i, 'end_date'].values[0]} "
                f"{display_df.loc[display_df['id'] == i, 'end_time'].values[0]} | "
                f"{display_df.loc[display_df['id'] == i, 'equipment'].values[0]} "
                f"({display_df.loc[display_df['id'] == i, 'user'].values[0]})"
            ),
        )

        target_row = display_df[display_df["id"] == del_id].iloc[0]

        # 他人の予約を選んでいるときの警告
        is_other_user = bool(
            saved_user.strip() and target_row["user"].strip() != saved_user.strip()
        )
        if is_other_user:
            st.warning(
                f"⚠️ **他の人（{target_row['user']}さん）の予約**を選択しています！"
                f"（この端末の登録名：{saved_user}）"
            )

        confirm_del = st.checkbox(
            f"ID:{del_id}（{target_row['date']} {target_row['start_time']}–{target_row['end_date']} {target_row['end_time']} / {target_row['equipment']} / {target_row['user']}）を削除することに同意する"
        )
        if st.button("選択した予約を削除する", disabled=not confirm_del):
            delete_reservation(int(del_id))
            st.success(f"ID:{del_id} の予約を削除しました。")
            st.rerun()

        # --- 予約の変更（編集） ---
        st.subheader("予約の変更")
        with st.form("edit_reservation_form"):
            eq_idx = eq_keys.index(target_row["equipment"]) if target_row["equipment"] in eq_keys else 0
            edit_eq = st.selectbox("装置", eq_keys, index=eq_idx)
            edit_user = st.text_input("氏名", value=target_row["user"])

            ec1, ec2 = st.columns(2)
            with ec1:
                edit_sdate = st.date_input(
                    "開始日",
                    datetime.datetime.strptime(target_row["date"], "%Y-%m-%d").date(),
                )
            with ec2:
                edit_stime = st.time_input(
                    "開始時刻",
                    datetime.datetime.strptime(target_row["start_time"], "%H:%M").time(),
                    step=900,
                )

            ec3, ec4 = st.columns(2)
            with ec3:
                edit_edate = st.date_input(
                    "終了日",
                    datetime.datetime.strptime(target_row["end_date"], "%Y-%m-%d").date(),
                )
            with ec4:
                edit_etime = st.time_input(
                    "終了時刻",
                    datetime.datetime.strptime(target_row["end_time"], "%H:%M").time(),
                    step=900,
                )

            edit_color = st.color_picker(
                "予約バーの色",
                value=target_row["color"] if target_row["color"].startswith("#") else "#3788d8",
            )
            edit_note = st.text_input("メモ・サンプル名など（任意）", value=target_row["note"])
            edit_email = st.text_input("通知用メール（任意）", value=target_row["email"])

            confirm_edit = st.checkbox(
                f"ID:{del_id}（{target_row['user']}さんの予約）を変更することに同意する"
            )

            if st.form_submit_button("この内容で変更を保存する"):
                if not confirm_edit:
                    st.warning("変更するには確認のチェックボックスにチェックを入れてください。")
                else:
                    s_dt = datetime.datetime.combine(edit_sdate, edit_stime)
                    e_dt = datetime.datetime.combine(edit_edate, edit_etime)
                    other_df = df[df["id"] != del_id]

                    if not edit_user.strip():
                        st.error("氏名を入力してください。")
                    elif s_dt >= e_dt:
                        st.error("終了日時は開始日時より後に設定してください。")
                    elif has_conflict(other_df, edit_eq, s_dt, e_dt):
                        st.error(f"【重複】{edit_eq} はその時間帯にすでに他の予約があります。")
                    else:
                        # 開始日時やメールアドレスを変更した場合は未通知に戻す
                        reset_notified = (
                            ""
                            if (
                                edit_sdate.strftime("%Y-%m-%d") != target_row["date"]
                                or edit_stime.strftime("%H:%M") != target_row["start_time"]
                                or edit_email.strip() != target_row["email"]
                            )
                            else target_row["notified"]
                        )
                        updated_row = {
                            "id": int(del_id),
                            "equipment": edit_eq,
                            "user": edit_user.strip(),
                            "date": edit_sdate.strftime("%Y-%m-%d"),
                            "start_time": edit_stime.strftime("%H:%M"),
                            "end_date": edit_edate.strftime("%Y-%m-%d"),
                            "end_time": edit_etime.strftime("%H:%M"),
                            "note": edit_note.strip(),
                            "color": edit_color,
                            "email": edit_email.strip(),
                            "notified": reset_notified,
                        }
                        update_reservation(int(del_id), updated_row)
                        st.success(f"ID:{del_id} の予約を変更しました。")
                        st.rerun()

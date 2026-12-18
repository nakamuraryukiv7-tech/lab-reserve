import datetime
import os
import gspread
import pandas as pd
import streamlit as st
from google.oauth2.service_account import Credentials
from streamlit_calendar import calendar

st.set_page_config(page_title="研究室 装置予約システム", layout="wide")

SPREADSHEET_ID = "1EUxOVUCyyyxUrPuZLzMkw7tWLFzzoaRaaLUivT5-6nw"
SHEET_NAME = "reservations"

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

EQUIPMENT = {
    "Fluorolog (Ex, Em, Lifetime)": {"category": "発光・寿命", "color": "#1f77b4"},
    "FP-6300 (QY, Phos)": {"category": "発光・寿命", "color": "#2ca02c"},
    "FP-8550 (Ex, Em, Phos)": {"category": "発光・寿命", "color": "#17becf"},
    "Nd:YAG Laser (Lifetime)": {"category": "発光・寿命", "color": "#d62728"},
    "Streak Camera": {"category": "発光・寿命", "color": "#9467bd"},
    "PMA-12 (Em)": {"category": "発光・寿命", "color": "#8c564b"},
    "Cryostat (Red)": {"category": "温度制御", "color": "#e31a1c"},
    "Cryostat (Blue)": {"category": "温度制御", "color": "#0066cc"},
    "RF-6000 (Ex, Em)": {"category": "分光", "color": "#ff7f0e"},
    "V-670 (Abs)": {"category": "分光", "color": "#bcbd22"},
    "FT-IR 4600": {"category": "分光", "color": "#7f7f7f"},
    "DLS": {"category": "物性", "color": "#e377c2"},
    "Force Tensiometer K20": {"category": "物性", "color": "#393b79"},
    "GC": {"category": "分析", "color": "#637939"},
    "HPLC": {"category": "分析", "color": "#8c6d31"},
    "Glovebox": {"category": "設備", "color": "#5254a3"},
}

COLUMNS = ["id", "equipment", "user", "date", "start_time", "end_time", "note"]

USER_COLORS = [
    "#00e600", "#ff9900", "#000080", "#ffffff",
    "#e6194b", "#3cb44b", "#4363d8", "#f58231",
    "#911eb4", "#46f0f0", "#f032e6", "#bcf60c",
]


def get_user_color(name: str):
    """氏名から固定の色（背景色・文字色）を割り当てる"""
    idx = sum(ord(c) for c in name) % len(USER_COLORS)
    bg = USER_COLORS[idx]
    dark_bgs = {"#000080", "#4363d8", "#911eb4", "#e6194b"}
    text = "#ffffff" if bg in dark_bgs else "#000000"
    return bg, text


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
    for col in ["equipment", "user", "date", "start_time", "end_time", "note"]:
        if col in df.columns:
            df[col] = df[col].astype(str)
    return df


def add_reservation(new_row: dict) -> None:
    ws = get_worksheet()
    ws.append_row([new_row[col] for col in COLUMNS])


def update_reservation(edit_id: int, updated_row: dict) -> None:
    ws = get_worksheet()
    cell = ws.find(str(edit_id), in_column=1)
    if cell:
        row_values = [updated_row[col] for col in COLUMNS]
        ws.update(f"A{cell.row}:G{cell.row}", [row_values])


def delete_reservation(del_id: int) -> None:
    ws = get_worksheet()
    cell = ws.find(str(del_id), in_column=1)
    if cell:
        ws.delete_rows(cell.row)


def has_conflict(
    df: pd.DataFrame, equipment: str, date_str: str, start_str: str, end_str: str
) -> bool:
    if df.empty:
        return False
    same_eq_date = df[(df["equipment"] == equipment) & (df["date"] == date_str)]
    for _, row in same_eq_date.iterrows():
        if start_str < row["end_time"] and end_str > row["start_time"]:
            return True
    return False


st.title("研究室 装置予約システム")

df = load_data()


with st.sidebar:
    st.header("新規予約")
    eq_name = st.selectbox("装置", list(EQUIPMENT.keys()))
    user_name = st.text_input("氏名", placeholder="例：中村")
    res_date = st.date_input("利用日", datetime.date.today())

    col1, col2 = st.columns(2)
    with col1:
        start_time = st.time_input("開始", datetime.time(10, 0), step=1800)
    with col2:
        end_time = st.time_input("終了", datetime.time(12, 0), step=1800)

    note = st.text_input("メモ・サンプル名など（任意）")

    if st.button("予約を登録する", type="primary", use_container_width=True):
        date_str = res_date.strftime("%Y-%m-%d")
        start_str = start_time.strftime("%H:%M")
        end_str = end_time.strftime("%H:%M")

        if not user_name.strip():
            st.error("氏名を入力してください。")
        elif start_str >= end_str:
            st.error("終了時刻は開始時刻より後に設定してください。")
        elif has_conflict(df, eq_name, date_str, start_str, end_str):
            st.error(f"【重複】{eq_name} はその時間帯にすでに予約があります。")
        else:
            new_id = int(df["id"].max()) + 1 if not df.empty else 1
            new_row = {
                "id": new_id,
                "equipment": eq_name,
                "user": user_name.strip(),
                "date": date_str,
                "start_time": start_str,
                "end_time": end_str,
                "note": note.strip(),
            }
            add_reservation(new_row)
            st.success(f"{eq_name} を {date_str} {start_str}–{end_str} で予約しました。")
            st.rerun()

# --- メイン
selected_date = st.date_input("表示する日付", datetime.date.today())

filter_eq = st.multiselect(
    "表示する装置を絞り込む（未選択で全表示）",
    options=list(EQUIPMENT.keys()),
)
target_eqs = filter_eq if filter_eq else list(EQUIPMENT.keys())
view_df = df[df["equipment"].isin(target_eqs)] if not df.empty else df

# 縦軸
resources = [{"id": eq, "title": eq} for eq in target_eqs]

# 横軸
events = []
if not view_df.empty:
    for _, row in view_df.iterrows():
        bg_color, text_color = get_user_color(row["user"])
        title = row["user"]
        if row["note"].strip():
            title += f" | {row['note']}"
        events.append(
            {
                "resourceId": row["equipment"],
                "title": title,
                "start": f"{row['date']}T{row['start_time']}:00",
                "end": f"{row['date']}T{row['end_time']}:00",
                "backgroundColor": bg_color,
                "borderColor": "#000000",
                "textColor": text_color,
            }
        )

calendar_options = {
    "initialView": "resourceTimelineDay",
    "initialDate": selected_date.strftime("%Y-%m-%d"),
    "locale": "ja",
    "slotMinTime": "00:00:00",
    "slotMaxTime": "24:00:00",
    "slotDuration": "01:00:00",
    "resourceAreaWidth": "240px",
    "resourceAreaHeaderContent": "装置名",
    "headerToolbar": {
        "left": "prev,next today",
        "center": "title",
        "right": "resourceTimelineDay,resourceTimelineWeek",
    },
    "height": 680,
    "nowIndicator": True,
    "resources": resources,
}

calendar(events=events, options=calendar_options)

st.subheader("予約一覧・キャンセル")
if view_df.empty:
    st.info("まだ予約はありません。左のサイドバーから登録してみてください。")
else:
    display_df = view_df.sort_values(by=["date", "start_time"])
    st.dataframe(display_df, use_container_width=True, hide_index=True)

    del_id = st.selectbox(
        "削除・変更する予約IDを選択",
        options=display_df["id"].tolist(),
        format_func=lambda i: (
            f"ID:{i} | "
            f"{display_df.loc[display_df['id'] == i, 'date'].values[0]} "
            f"{display_df.loc[display_df['id'] == i, 'start_time'].values[0]}–"
            f"{display_df.loc[display_df['id'] == i, 'end_time'].values[0]} | "
            f"{display_df.loc[display_df['id'] == i, 'equipment'].values[0]} "
            f"({display_df.loc[display_df['id'] == i, 'user'].values[0]})"
        ),
    )

    target_row = display_df[display_df["id"] == del_id].iloc[0]
    confirm_del = st.checkbox(
        f"ID:{del_id}（{target_row['date']} {target_row['start_time']}–{target_row['end_time']} / {target_row['equipment']} / {target_row['user']}）を削除することに同意する"
    )
    if st.button("選択した予約を削除する", disabled=not confirm_del):
        delete_reservation(int(del_id))
        st.success(f"ID:{del_id} の予約を削除しました。")
        st.rerun()

    st.subheader("予約の変更")
    edit_row = target_row

    with st.form("edit_reservation_form"):
        eq_keys = list(EQUIPMENT.keys())
        eq_idx = eq_keys.index(edit_row["equipment"]) if edit_row["equipment"] in eq_keys else 0
        edit_eq = st.selectbox("装置", eq_keys, index=eq_idx)
        edit_user = st.text_input("氏名", value=edit_row["user"])
        edit_date = st.date_input(
            "利用日",
            datetime.datetime.strptime(edit_row["date"], "%Y-%m-%d").date(),
        )
        c1, c2 = st.columns(2)
        with c1:
            edit_start = st.time_input(
                "開始",
                datetime.datetime.strptime(edit_row["start_time"], "%H:%M").time(),
                step=1800,
            )
        with c2:
            edit_end = st.time_input(
                "終了",
                datetime.datetime.strptime(edit_row["end_time"], "%H:%M").time(),
                step=1800,
            )
        edit_note = st.text_input("メモ・サンプル名など（任意）", value=edit_row["note"])

        if st.form_submit_button("この内容で変更を保存する"):
            date_str = edit_date.strftime("%Y-%m-%d")
            start_str = edit_start.strftime("%H:%M")
            end_str = edit_end.strftime("%H:%M")

            other_df = df[df["id"] != del_id]

            if not edit_user.strip():
                st.error("氏名を入力してください。")
            elif start_str >= end_str:
                st.error("終了時刻は開始時刻より後に設定してください。")
            elif has_conflict(other_df, edit_eq, date_str, start_str, end_str):
                st.error(f"【重複】{edit_eq} はその時間帯にすでに他の予約があります。")
            else:
                updated_row = {
                    "id": int(del_id),
                    "equipment": edit_eq,
                    "user": edit_user.strip(),
                    "date": date_str,
                    "start_time": start_str,
                    "end_time": end_str,
                    "note": edit_note.strip(),
                }
                update_reservation(int(del_id), updated_row)
                st.success(f"ID:{del_id} の予約を変更しました。")
                st.rerun()

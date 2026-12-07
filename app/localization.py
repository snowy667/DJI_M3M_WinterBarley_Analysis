"""Streamlit presentation locale helpers."""
import streamlit as st
from functools import partial
from m3m.platform_translate import translate,translate_data,localize_frame,season_label

def language():return st.session_state.get('ui_language','en')
def t(text):return translate(text,language())
def data_t(value):return translate_data(value,language())
def frame_t(value,columns=True):return localize_frame(value,language(),columns=columns)
def season_t(metadata,locale=None):return season_label(metadata,locale or language())

def label_formatter():
    # Capture the render locale: widget serialization may happen after a toggle.
    """创建绑定当前语言的格式化函数，避免语言切换后控件序列化时读到旧语言。"""
    return partial(translate,language=language())

def toggle_language():
    """在中文和英文之间切换会话状态中的界面语言。"""
    st.session_state.ui_language='zh' if language()=='en' else 'en'

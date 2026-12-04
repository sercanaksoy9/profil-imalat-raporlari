"""Basit şifre ekranı.

Şifre koda yazılmaz; Streamlit'in Secrets bölümünden okunur:
    parola = "..."            (Streamlit Cloud: App settings → Secrets)
Bu bilgisayarda .streamlit/secrets.toml dosyasından (git'e girmez).
Render / kendi sunucu: PAROLA ortam değişkeninden.
Secrets'ta 'parola' tanımlı değilse şifre sorulmaz (ör. kendi bilgisayarında).
Doğru girilen şifre tarayıcı oturumu boyunca hatırlanır.
"""
import hmac
import os

import streamlit as st


def _tanimli_parola():
    if os.environ.get("PAROLA"):
        return os.environ["PAROLA"]
    try:
        deger = st.secrets.get("parola")
    except Exception:              # secrets dosyası hiç yoksa
        return None
    return str(deger) if deger else None


def parola_kontrol(uygulama_adi):
    """Şifre doğruysa True döner; değilse giriş kutusunu gösterip sayfayı durdurur."""
    parola = _tanimli_parola()
    if parola is None or st.session_state.get("_parola_ok"):
        return True
    from ortak import KABUK
    st.markdown(f"""<style>
.st-key-parola_ekrani {{ max-width: 470px; margin: 3.2rem auto 0 auto; }}
@media (max-width: 640px) {{ .st-key-parola_ekrani {{ margin-top: .5rem; }} }}
.parola-bas {{ text-align: center; margin-bottom: 1.2rem; }}
.parola-bas .kilit {{ width: 3.4rem; height: 3.4rem; border-radius: 50%; background: #e6edf6;
  display: grid; place-items: center; margin: 0 auto .9rem auto; color: {KABUK}; }}
.parola-bas .ad {{ font-size: 1.4rem; font-weight: 700; color: #1d2d3e; }}
.parola-bas .not {{ font-size: .85rem; color: #4f6680; margin-top: .3rem; }}
.st-key-parola_ekrani [data-testid="stForm"] {{ background: #fff; border: 1px solid #e1e5ea;
  border-radius: 12px; padding: 1.1rem 1rem 1rem 1rem; box-shadow: 0 2px 8px rgba(15,30,50,.07); }}
.st-key-parola_ekrani [data-testid="stFormSubmitButton"] button {{ background: {KABUK};
  border-color: {KABUK}; color: #fff; font-weight: 600; min-height: 2.6rem; }}
.st-key-parola_ekrani [data-testid="stFormSubmitButton"] button:hover {{ background: #16304f;
  border-color: #16304f; color: #fff; }}
</style>""", unsafe_allow_html=True)
    with st.container(key="parola_ekrani"):
        st.markdown(
            '<div class="parola-bas"><div class="kilit"><svg width="22" height="22" viewBox="0 0 24 24" '
            'fill="currentColor"><path d="M12 1a5 5 0 0 0-5 5v3H6a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h12a2 2 0 0 0 '
            '2-2V11a2 2 0 0 0-2-2h-1V6a5 5 0 0 0-5-5zm-3 8V6a3 3 0 1 1 6 0v3H9zm3 4a2 2 0 0 1 1 3.73V19h-2'
            'v-2.27A2 2 0 0 1 12 13z"/></svg></div>'
            f'<div class="ad">{uygulama_adi}</div><div class="not">Devam etmek için şifreyi girin.</div></div>',
            unsafe_allow_html=True)
        with st.form("parola_formu", clear_on_submit=True):
            girilen = st.text_input("Şifre", type="password")
            gonder = st.form_submit_button("Giriş", width="stretch")
        if gonder:
            if hmac.compare_digest(girilen.encode(), parola.encode()):
                st.session_state["_parola_ok"] = True
                st.rerun()
            st.error("Şifre hatalı.")
    st.stop()

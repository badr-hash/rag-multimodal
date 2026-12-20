import pathlib, tempfile
import streamlit as st
import tools
import agent as agent_mod
import cmms_db
from agent import build_agent, ask
from ingest import ingest_pdf, describe_photo

st.set_page_config(page_title="MaintiDoc", page_icon="🔧")
st.title("🔧 MaintiDoc — RAG multimodal")

@st.cache_resource
def get_agent():
    return build_agent()


@st.cache_resource
def init_cmms():
    try:
        cmms_db.init_schema()
        return None
    except Exception as e:  # noqa: BLE001
        return f"{type(e).__name__}: {e}"


db_error = init_cmms()
get_agent()  # construit l'agent dès le démarrage : l'état de la connexion MCP est ainsi connu pour la barre latérale

with st.sidebar:
    pdf = st.file_uploader("Document PDF", type="pdf")
    if pdf and st.button("Indexer le document"):
        p = pathlib.Path(tempfile.gettempdir()) / pdf.name
        p.write_bytes(pdf.getvalue())
        with st.status("Indexation…") as s:
            stats = ingest_pdf(str(p), progress=lambda m: s.update(label=m))
        st.success(f"{stats['pages']} pages, {stats['tables']} tableaux, {stats['images']} images")
    photo = st.file_uploader("Photo (optionnel)", type=["png", "jpg", "jpeg"])

if "chat" not in st.session_state:
    st.session_state.chat = []

for m in st.session_state.chat:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])

if q := st.chat_input("Votre question technique…"):
    st.session_state.chat.append({"role": "user", "content": q})
    with st.chat_message("user"):
        st.markdown(q)
    full_q = q
    if photo:
        p = pathlib.Path(tempfile.gettempdir()) / photo.name
        p.write_bytes(photo.getvalue())
        full_q += f"\n\n[Description automatique de la photo jointe : {describe_photo(str(p))}]"
        st.sidebar.image(photo)
    tools.SOURCES.clear()
    with st.chat_message("assistant"):
        with st.spinner("Recherche…"):
            ans = ask(get_agent(), st.session_state.chat[:-1], full_q)
        st.markdown(ans)
        with st.expander("Sources consultées"):
            seen = set()
            for s in tools.SOURCES:
                key = (s.get("source"), s.get("page"), s.get("type"), s.get("image_path"))
                if key in seen: continue
                seen.add(key)
                st.caption(f"{s.get('source')} — p.{s.get('page')} ({s.get('type')})")
                if s.get("image_path"):
                    st.image(s["image_path"])
    st.session_state.chat.append({"role": "assistant", "content": ans})

# ---------------------------------------------------------------- Étape 3 : validation humaine des tickets
# (placé en fin de script pour qu'un brouillon créé pendant la réponse apparaisse immédiatement)
with st.sidebar:
    st.divider()
    st.subheader("🎫 Tickets à valider")
    if agent_mod.MCP_STATUS["ok"] and not db_error:
        st.caption("GMAO connectée via MCP : " + ", ".join(agent_mod.MCP_STATUS["tools"]))
    else:
        st.warning("GMAO indisponible (mode documentation seule). "
                   + (db_error or agent_mod.MCP_STATUS["error"] or "Raison inconnue."))
    user = st.text_input("Votre nom (requis pour valider)", key="validator")
    if not db_error:
        drafts = cmms_db.list_tickets("brouillon")
        if not drafts:
            st.caption("Aucun brouillon en attente.")
        for t in drafts:
            with st.expander(f"#{t['id']} — {t['titre']}", expanded=True):
                st.caption(f"{t['equipement_id']} · {t['equipement']} · créé le {t['cree_le']:%d/%m/%Y %H:%M}")
                titre = st.text_input("Titre", t["titre"], key=f"ti{t['id']}")
                desc = st.text_area("Description", t["description"], key=f"de{t['id']}", height=140)
                prio = st.selectbox("Priorité", cmms_db.PRIORITES,
                                    index=cmms_db.PRIORITES.index(t["priorite"]), key=f"pr{t['id']}")
                st.markdown("**Sources citées**")
                for src in t["sources"]:
                    st.caption(f"• {src}")
                motif = st.text_input("Motif (si rejet)", key=f"mo{t['id']}")
                c1, c2 = st.columns(2)
                if c1.button("✅ Valider", key=f"ok{t['id']}"):
                    if not user.strip():
                        st.error("Saisissez votre nom pour valider.")
                    else:
                        cmms_db.update_draft(t["id"], titre, desc, prio, user)
                        cmms_db.decide(t["id"], "valide", user)
                        st.rerun()
                if c2.button("❌ Rejeter", key=f"ko{t['id']}"):
                    if not user.strip():
                        st.error("Saisissez votre nom pour rejeter.")
                    else:
                        cmms_db.decide(t["id"], "rejete", user, motif or None)
                        st.rerun()
        with st.expander("Historique des décisions"):
            done = cmms_db.list_tickets("valide") + cmms_db.list_tickets("rejete")
            for t in sorted(done, key=lambda x: x["decide_le"], reverse=True)[:15]:
                st.caption(f"#{t['id']} {t['statut']} — {t['titre']} ({t['decide_par']})")
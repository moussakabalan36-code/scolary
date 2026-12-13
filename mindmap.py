"""Mind map: the model finds the structure, then it is drawn as a tree."""

import html
import json

import requests
import streamlit as st

from video import pick_parts

MAP_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "branches": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "children": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["title", "children"],
            },
        },
    },
    "required": ["title", "branches"],
}

COLORS = ["#5BA4FF", "#FF7A70", "#FFB547", "#B190FF", "#35D2B0", "#F58AD0", "#6FD27F"]
ROOT_W, BRANCH_W, LEAF_W = 180, 170, 210
ROW, GAP = 50, 70  # Row height, space between columns
MAX_BRANCHES, MAX_CHILDREN = 7, 5


def generate(chunks: list[dict], language: str, stream_model, limit: int) -> dict:
    if language == "Same as file":
        language = "the same language as the excerpts"
    parts = pick_parts(chunks, limit)
    context = "\n\n".join(part["text"] for part in parts)
    prompt = (
        f"Make a mind map of this study material in {language}, based only on the "
        f"excerpts. 'title' is the main topic (at most 5 words). Give 4 to "
        f"{MAX_BRANCHES} 'branches' for the main ideas, each with a 'title' (at most "
        f"4 words) and 2 to {MAX_CHILDREN} 'children': short facts, terms or steps of "
        "at most 7 words each. Put related things under the same branch and keep the "
        "order of the material. Use plain text without symbols or markdown. Do not "
        "invent facts. Respond in JSON.\n\n"
        f"EXCERPTS:\n{context}"
    )
    raw = "".join(stream_model([{"role": "user", "content": prompt}], 0.2, MAP_SCHEMA))
    return parse(raw)


def parse(raw: str) -> dict:
    data = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
    branches = []
    for branch in data.get("branches", []):
        title = str(branch.get("title", "")).strip()[:60]
        children = [str(c).strip()[:90] for c in branch.get("children", []) if str(c).strip()]
        if title:
            branches.append({"title": title, "children": children[:MAX_CHILDREN]})
    title = str(data.get("title", "")).strip()[:60]
    if not title or not branches:
        raise ValueError("The model did not return a usable mind map. Try again.")
    return {"title": title, "branches": branches[:MAX_BRANCHES]}


def layout(tree: dict) -> dict:
    """Pixel positions: root on the left, branches in the middle, children on the right."""
    x_branch = ROOT_W + GAP
    x_leaf = x_branch + BRANCH_W + GAP
    row, branches = 0, []
    for number, branch in enumerate(tree["branches"]):
        start = row
        leaves = []
        for text in branch["children"]:
            leaves.append({"text": text, "y": row * ROW + ROW / 2})
            row += 1
        if not leaves:
            row += 1
        middle = (start + row) * ROW / 2
        branches.append({"text": branch["title"], "y": middle, "leaves": leaves,
                         "color": COLORS[number % len(COLORS)]})
    height = max(row, 1) * ROW
    return {"x_branch": x_branch, "x_leaf": x_leaf, "width": x_leaf + LEAF_W,
            "height": height, "root_y": height / 2, "branches": branches}


def curve(x1: float, y1: float, x2: float, y2: float) -> str:
    middle = (x1 + x2) / 2
    return f"M{x1:.0f},{y1:.0f} C{middle:.0f},{y1:.0f} {middle:.0f},{y2:.0f} {x2:.0f},{y2:.0f}"


def body(tree: dict) -> str:
    """The map as HTML boxes over an SVG of curved lines."""
    box = layout(tree)
    lines, nodes = "", ""
    nodes += (f'<div class="n root" dir="auto" style="left:0;top:{box["root_y"] - 36:.0f}px">'
              f'{html.escape(tree["title"])}</div>')
    for item in box["branches"]:
        color = item["color"]
        lines += (f'<path d="{curve(ROOT_W, box["root_y"], box["x_branch"], item["y"])}" '
                  f'stroke="{color}" stroke-width="3" fill="none"/>')
        nodes += (f'<div class="n branch" dir="auto" style="left:{box["x_branch"]}px;'
                  f'top:{item["y"] - 22:.0f}px;border-color:{color};'
                  f'background:{color}26">{html.escape(item["text"])}</div>')
        for leaf in item["leaves"]:
            lines += (f'<path d="{curve(box["x_branch"] + BRANCH_W, item["y"], box["x_leaf"], leaf["y"])}" '
                      f'stroke="{color}" stroke-width="2" fill="none" opacity=".7"/>')
            nodes += (f'<div class="n leaf" dir="auto" style="left:{box["x_leaf"]}px;'
                      f'top:{leaf["y"] - 21:.0f}px;border-color:{color}">'
                      f'{html.escape(leaf["text"])}</div>')
    return (f'<div class="map" style="width:{box["width"]}px;height:{box["height"]}px">'
            f'<svg width="{box["width"]}" height="{box["height"]}">{lines}</svg>{nodes}</div>')


def css(light: bool) -> str:
    ink, bg, card = ("#171A2E", "#F4F5FC", "#FFFFFF") if light else ("#ECEEF9", "#0F1120", "#181B2E")
    return f"""<style>
  html, body {{ margin: 0; background: {bg}; color: {ink};
               font-family: system-ui, "Segoe UI", Tahoma, Arial, sans-serif; }}
  .wrap {{ padding: 16px; overflow-x: auto; }}
  .map {{ position: relative; }}
  .map svg {{ position: absolute; left: 0; top: 0; }}
  .n {{ position: absolute; display: flex; align-items: center; box-sizing: border-box;
        padding: 4px 12px; border: 2px solid; border-radius: 14px; font-size: 13px;
        line-height: 1.35; overflow: hidden; }}
  .root {{ width: {ROOT_W}px; height: 72px; justify-content: center; text-align: center;
           font-size: 16px; font-weight: 700; border-color: #9AA5FF; background: #9AA5FF33; }}
  .branch {{ width: {BRANCH_W}px; height: 44px; font-weight: 700; }}
  .leaf {{ width: {LEAF_W}px; height: 42px; background: {card}; }}
</style>"""


def page(tree: dict, light: bool = False) -> str:
    return (f'<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width, initial-scale=1"><title>{html.escape(tree["title"])}'
            f'</title>{css(light)}</head><body><div class="wrap">{body(tree)}</div></body></html>')


def show(markup: str, height: int) -> None:
    if hasattr(st, "iframe"):
        st.iframe(markup, height=height)
    else:
        import streamlit.components.v1 as components
        components.html(markup, height=height, scrolling=True)


def render_mindmap(doc: dict, chunks: list[dict], stream_model, languages: list[str],
                   limit: int) -> None:
    language = st.selectbox("Language", languages, key="map_language")
    label = "🔄 Make a new map" if doc.get("mindmap") else "🧠 Create mind map"
    if st.button(label, type="primary", key="map_create"):
        try:
            with st.spinner("Finding the main ideas..."):
                doc["mindmap"] = generate(chunks, language, stream_model, limit)
        except requests.ConnectionError:
            st.error("Could not reach the model. Check your internet or Ollama.")
        except requests.Timeout:
            st.error("The model took too long. Please try again.")
        except (requests.RequestException, RuntimeError, ValueError, KeyError,
                TypeError, AttributeError) as error:
            st.error(f"Could not create the map: {error}")

    tree = doc.get("mindmap")
    if not tree:
        st.caption("The map shows the main ideas of the file and how they connect.")
        return
    light = bool(st.session_state.get("light_mode"))
    show(page(tree, light), layout(tree)["height"] + 50)
    st.caption("Swipe sideways to see the whole map.")
    st.download_button(
        "⬇️ Download the map", data=page(tree, light), file_name="mind-map.html",
        mime="text/html", key="map_download",
        help="Open the file in a browser, then press Ctrl+P to print or save as PDF.",
    )
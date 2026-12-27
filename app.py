#!/usr/bin/env python3
import base64
import json
import os
import secrets
import socket
import sys
import uuid
import queue
import threading
import time
from email import policy
from email.parser import BytesParser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib import request as urlrequest
from urllib.error import HTTPError, URLError

BASE_DIR = Path(__file__).resolve().parent
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "5050"))
API_URL = "https://api.openai.com/v1/images/edits"
VISION_API_URL = "https://api.openai.com/v1/responses"
MODEL = os.environ.get("OPENAI_IMAGE_MODEL", "gpt-image-2.5-sunburst")
VISION_MODEL = os.environ.get("OPENAI_VISION_MODEL", "gpt-6-luna")
QUALITY = os.environ.get("OPENAI_IMAGE_QUALITY", "medium")
MAX_UPLOAD = 20 * 1024 * 1024
GENERATION_WORKERS = max(1, int(os.environ.get("GENERATION_WORKERS", "2")))
MAX_QUEUE_LENGTH = max(5, int(os.environ.get("MAX_QUEUE_LENGTH", "80")))
JOB_TTL_SECONDS = max(300, int(os.environ.get("JOB_TTL_SECONDS", "1800")))
ENABLE_LOAD_TEST = os.environ.get("ENABLE_LOAD_TEST", "false").lower() in ("1", "true", "yes")
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "").strip()
STARTED_AT = time.time()


PROGRAMS = {
    "direction": {
        "label": "找到自己的方向",
        "scene": "a thoughtful but energetic career exploration setting in Taiwan, with creative learning, mentoring, notebooks, small-group discussion and a sense of discovering direction",
        "primary": {
            "name": "115 年南投縣青年職涯發展計畫",
            "reason": "透過職涯探索、企業參訪及實際體驗，走進不同產業與工作現場，從體驗中更認識自己的興趣、能力與未來方向。",
            "url": "https://youth.nantou.gov.tw/zh-TW/career/a6536a87-10b8-4eef-a7ed-a1abbf04f413",
        },
        "secondary": {
            "name": "115 年 NEXT⁺實驗室－在地導向人才培育計畫",
            "reason": "從南投的地方、產業與生活議題出發，透過永續、材料、品牌、遊程與空間等主題課程及實作交流，累積地方與產業實務能力。",
            "url": "https://youth.nantou.gov.tw/zh-TW/career/5d640c13-36d5-4413-aed4-d347bc16237e",
        },
    },
    "work": {
        "label": "把喜歡的事變成工作",
        "scene": "a warm contemporary workplace in Taiwan connected to the person's interests, collaborative and hands-on rather than corporate, with real work in progress",
        "primary": {
            "name": "115 年度「青年好投路」企業職場實習獎勵計畫",
            "reason": "透過產官學媒合，提供青年進入南投企業實習、累積真實職場經驗的機會，也有交通補助與實習單位培訓獎勵。",
            "url": "https://youth.nantou.gov.tw/zh-TW/career/5d640c13-36d5-4413-aed4-d347bc16237e/ef489d9f-aa3f-4c9b-8f9f-3a0f7e754064",
        },
        "secondary": {
            "name": "115 年度「青年好投路」就業獎勵金計畫",
            "reason": "鼓勵設籍南投且符合資格的青年穩定就業；文件註明 115 年度經費已用罄並停止受理，可先了解計畫內容與後續公告。",
            "url": "https://youth.nantou.gov.tw/zh-TW/about/3149e14b-08c7-4a82-b432-443d0f72bc86/b6fc0903-58db-466d-bcf7-7ce73783069b",
        },
    },
    "startup": {
        "label": "把一個點子做成真的",
        "scene": "an independent creative studio or small startup workspace in Taiwan, practical and lived-in, with prototypes, sketches, tools, customers or collaborators nearby",
        "primary": {
            "name": "115 年度南投縣青年創業諮詢輔導計畫",
            "reason": "提供創業需求評估、諮詢輔導、貸款與利息補貼資訊、獎補助資源及創業課程，協助釐清創業方向與經營問題。",
            "url": "https://youth.nantou.gov.tw/zh-TW/startup-guidance/7ea3a296-e2cc-4c20-8e3e-fbfb0c4db3a4/78864f04-a758-45b7-96e5-a4e9602ca3c1",
        },
        "secondary": {
            "name": "南投縣青年創業貸款及中小企業融資一般貸款",
            "reason": "提供南投青年創業者及中小企業融資管道；符合規定的青年創業貸款，貸款利息由縣府全額補貼最長 5 年。",
            "url": "https://youth.nantou.gov.tw/zh-TW/startup-guidance/ef038537-9fe8-4aeb-aa96-5105ef735108/5d5cec13-588e-49de-871b-5453fedaf1c1",
        },
    },
    "local": {
        "label": "留在一個地方，做長久的事",
        "scene": "a lively local community setting in Nantou or central Taiwan, with neighborhood activity, plants, reused materials, small local businesses and people collaborating",
        "primary": {
            "name": "南投縣青年參與地方發展－點石成金 3.0 計畫",
            "reason": "鼓勵青年從青創品牌、產業共創、永續行動三大方向提出行動方案，結合在地特色與青年創意，讓地方想法逐步落實。",
            "url": "https://youth.nantou.gov.tw/zh-TW/volunteer/6381ea23-fc53-41c0-ad1a-f9f110a35440",
        },
        "secondary": {
            "name": "2026 用青春玩創意活動計畫",
            "reason": "以『玩轉空間』環境營造競賽為主要行動，從提案、設計到實作，讓對地方環境的觀察轉化為看得見的改變。",
            "url": "https://youth.nantou.gov.tw/zh-TW/volunteer/75295b65-76ee-4214-9d0b-e906922c6019/e030da99-3dee-44cc-8c33-570822acf9fb",
        },
    },
    "civic": {
        "label": "讓自己的聲音產生影響",
        "scene": "a youth public participation and volunteer setting in Taiwan, with small-group discussion, community action, field work, handwritten notes and people listening to one another",
        "primary": {
            "name": "青年有話大聲說暨青年事務發展計畫",
            "reason": "透過青年交流、議題討論與工作坊，從生活經驗與地方觀察出發，針對公共議題提出想法並形成青年提案。",
            "url": "https://youth.nantou.gov.tw/zh-TW/volunteer/cb92ea6e-c317-44f9-ade6-190100eeb9da/35f91590-3e04-4719-8022-719e6701f20c",
        },
        "secondary": {
            "name": "115 年度青投意合．獎勵青年志願服務團召募計畫",
            "reason": "鼓勵青年結合自身所學、專長與創意提出志願服務方案，透過實際行動投入服務、回應地方及社會需求。",
            "url": "https://youth.nantou.gov.tw/zh-TW/volunteer/c12ea1e8-5604-4ffb-8d9a-66fea72e3de7/c0f526c3-ed24-4925-9f1b-ba6aab363eca",
        },
    },
    "global": {
        "label": "去看看更大的世界",
        "scene": "an international exchange and learning journey, with a Taiwanese young adult in a real foreign-city or cross-cultural learning environment, curious and grounded rather than luxury travel",
        "primary": {
            "name": "青年百億海外圓夢基金計畫－海外翱翔組",
            "reason": "整合政府、民間與國際合作資源，提供青年赴海外參與國際組織見習、青年交流、創業與產業培訓及多元青年行動等機會。",
            "url": "https://twpathfinder.yda.gov.tw/about?idU=1",
        },
        "secondary": {
            "name": "「全球視野，在地實踐」：115 年南投縣推動地方創生與人才培育計畫",
            "reason": "透過『投青好樣／投青 Pro Max』提供青年海外見習與學習機會，並強調把國際經驗帶回南投、轉化為地方行動。",
            "url": "https://youth.nantou.gov.tw/zh-TW/career/7f79b32e-9dae-49cf-a3ee-2312694e6b12",
        },
    },
}

PLACE_SCENES = {
    "hometown": "Set the scene specifically in Nantou or central Taiwan: a believable Taiwanese hometown street or neighborhood, low-rise concrete/tile buildings, subtropical greenery, local storefront scale and everyday community life. Keep it contemporary and lived-in, not nostalgic theme-park Taiwan.",
    "city": "Set it in a contemporary Taiwanese city, preferably central Taiwan, with human-scale streets, studios, offices, transit, arcades or public spaces. The architecture and street proportions should read as Taiwan, not mainland China or a generic East Asian metropolis.",
    "nature": "Place the person in a believable Nantou landscape: foothills, mountain roads, rivers, farms, tea-growing areas, forests or outdoor community spaces. It should feel like daily life in Nantou, not a tourism poster.",
    "workspace": "Place the person in a personal studio, workshop, office, shop or small business in Taiwan, with Taiwanese spatial details and a genuinely used, lived-in feeling.",
    "world": "Place the person abroad in a believable learning, work, exchange or cultural setting. It should feel like a real lived experience rather than luxury tourism.",
    "unknown": "Create a visually open, surprising but realistic future environment rooted in Taiwan by default, preferably Nantou or central Taiwan, suggesting possibility without science fiction.",
}

LIFE_SCENES = {
    "together": "Show signs of collaboration: teammates, shared tables, notes, prototypes or a collective project, while keeping the participant as the clear main subject.",
    "creator": "Show personal authorship: their own work, studio, brand, tools, objects or a space that carries a distinct personal point of view.",
    "field": "Make the future feel active and close to real people and places, with movement through neighborhoods, public space or community work.",
    "learning": "Include subtle signs of continued learning such as books, workshop materials, experiments, mentoring or new skills in practice.",
    "explore": "Give the image a sense of movement, exchange and discovery, with a horizon beyond the immediate setting but without tourism clichés.",
    "balanced": "Let the future feel spacious and humane, with warmth, daylight and subtle signs that relationships, rest and everyday life still matter.",
}

WARDROBE_SILHOUETTES = [
    "relaxed contemporary tailoring with a cropped or softly structured jacket and wide or straight trousers, never a conventional office suit",
    "modern Taiwanese streetwear with clean oversized proportions, refined sneakers and one sculptural layer",
    "fashion-forward knitwear with a textured knit top, fluid trousers or skirt-like volume, and a polished everyday silhouette",
    "minimal architectural dressing with asymmetrical layering, crisp lines and modern proportions in wearable everyday fabrics",
    "elevated denim styling with a contemporary denim jacket or overshirt, refined separates and non-matching denim tones",
    "urban outdoor styling with a modern technical shell, lightweight functional layers and streamlined trousers, practical but fashion-conscious",
    "soft creative tailoring with an unstructured blazer, knit or tee base layer and relaxed trousers, expressive without feeling corporate",
    "contemporary gender-neutral layering with a long overshirt, clean inner layer, loose trousers and restrained statement footwear",
    "sport-luxe casual with a refined zip jacket, technical knit, modern track-inspired trousers and minimal sneakers",
    "independent-designer casual with unusual but believable proportions, layered textures and one artful detail",
    "modern workwear reinterpretation with a boxy jacket, clean utility trousers and contemporary shoes, explicitly without an apron",
    "lightweight Taiwan-weather layering with a short-sleeve overshirt, breathable knit, pleated or relaxed trousers and contemporary sandals or sneakers",
    "quietly polished monochrome dressing with tonal layers and strong silhouette rather than business-formal cues",
    "color-blocked contemporary casual with one bold modern piece balanced by simple refined basics",
    "modern vintage remix with a retro-inspired jacket or knit reinterpreted through current proportions, never costume-like",
    "clean creative-professional styling with a statement shirt, modern trousers and personal accessories, no tie and no standard suit",
    "contemporary travel styling with a lightweight bomber or field jacket, refined layers, functional crossbody or tote and comfortable modern footwear",
    "art-school inspired layering with a graphic-but-text-free top, fluid bottoms, modern eyewear or jewelry and confident proportions",
    "modern dress-or-skirt based styling when compatible with the reference person's presentation: clean sculptural lines, practical footwear and contemporary layering",
    "sleek contemporary one-piece or coordinated-set styling when compatible with the reference person's presentation, with modern fabric and subtle accessories",
    "premium casual layering built around a polo, cardigan, knit vest or collarless jacket with relaxed contemporary bottoms",
    "warm-weather contemporary look with breathable shirt or top, modern shorts or cropped trousers where contextually appropriate, and refined casual footwear",
    "creative evening-to-day styling with darker tones, elegant relaxed layers and a subtle statement accessory, still suitable for normal daily life",
    "modern community-action look using a fresh colored jacket or vest, clean tee or shirt and practical contemporary bottoms, avoiding beige-and-olive uniformity",
]

WARDROBE_PALETTES = [
    "ink navy, cool gray and clean white",
    "charcoal, graphite and silver-gray",
    "deep cobalt with cream and slate",
    "burgundy with warm gray and off-white",
    "forest green with navy and pale stone",
    "rust orange with charcoal and ecru",
    "soft lilac with gray and deep navy",
    "petrol blue with muted teal and black",
    "chocolate brown with sky blue and ivory",
    "black and white with one vivid red accent",
    "sand, dark brown and saturated blue — avoid an all-beige look",
    "muted mustard with deep green and charcoal",
    "monochrome black with varied textures",
    "soft gray with one bright citrus or electric-blue accent",
    "cream with dark denim and one jewel-tone accessory",
]

WARDROBE_MATERIALS = [
    "mix smooth technical fabric with natural cotton or knit texture",
    "use refined denim, jersey and a structured lightweight outer layer",
    "use textured knit, matte woven fabric and one subtle glossy technical element",
    "combine crisp shirting, fluid fabric and clean leather or canvas accessories",
    "use breathable Taiwan-appropriate fabrics with visible texture and movement",
    "combine a soft knit with a structured jacket or overshirt and modern footwear",
    "use modern recycled-looking technical textile, cotton and understated metal hardware",
    "use pleated or draped fabric with one structured layer for a contemporary silhouette",
]

STYLE_DETAILS = [
    "small contemporary jewelry if appropriate, plus a distinctive bag or eyewear",
    "modern glasses or sunglasses only if plausible, with clean sneakers or loafers",
    "one sculptural accessory such as a watch, ring, earrings, scarf or bag — never all at once",
    "a practical crossbody, tote or compact backpack with contemporary design",
    "distinctive modern footwear as the main styling accent, with the rest restrained",
    "minimal accessories but a clearly intentional haircut and grooming direction",
    "one tasteful color accent in shoes, bag, eyewear or jewelry",
    "subtle personal styling details that make the outfit feel owned rather than generated",
]

HAIR_GROOMING_DIRECTIONS = [
    "evolve the hairstyle into a polished contemporary cut that still feels recognizably theirs",
    "use a slightly more fashion-conscious haircut with natural texture and believable maintenance",
    "keep the person's core hair identity but update length, parting, texture or styling for a future contemporary look",
    "use a relaxed but intentional hairstyle with realistic age-appropriate density, gray or silver where appropriate",
    "give grooming a clean modern evolution rather than copying the exact current hairstyle",
    "allow a noticeably different but plausible hairstyle ten years in the future while preserving the person's identity and gender expression",
]


def build_wardrobe_profile(current_age):
    silhouette = secrets.choice(WARDROBE_SILHOUETTES)
    palette = secrets.choice(WARDROBE_PALETTES)
    materials = secrets.choice(WARDROBE_MATERIALS)
    detail = secrets.choice(STYLE_DETAILS)
    hair = secrets.choice(HAIR_GROOMING_DIRECTIONS)
    if current_age + 10 >= 60:
        age_style = "For an older adult, make this stylish and current without trying to dress them like a 20-year-old: refined proportions, excellent fit, contemporary color and confident personal taste."
    elif current_age + 10 >= 45:
        age_style = "For midlife, make the styling contemporary and expressive with confident fit, modern proportions and no conservative age stereotype."
    else:
        age_style = "Keep the styling youthful and contemporary without looking trend-costumed or influencer-generic."
    return f"Silhouette: {silhouette}. Palette: {palette}. Fabric direction: {materials}. Styling detail: {detail}. Hair/grooming: {hair}. {age_style}"




def age_guidance(current_age, target_age):
    if target_age < 20:
        return """AGE PROGRESSION DETAILS:
- Show a believable transition from adolescence toward young adulthood.
- Face should look a little more defined and mature, with less childlike softness.
- Hair and styling can feel slightly more intentional and adult.
- Clothing should feel like a plausible next life stage, still youthful but more self-directed."""
    if target_age < 30:
        return """AGE PROGRESSION DETAILS:
- Show a clear shift into young adulthood.
- Keep the skin fairly smooth, but reduce any teenager-like softness.
- Add more settled facial definition, more adult grooming or hairstyling, and a more self-possessed presence.
- Clothing can feel more intentional, independent and lived-in than the current age."""
    if target_age < 40:
        return """AGE PROGRESSION DETAILS:
- Show a visible but natural decade of maturity.
- Add subtle under-eye definition, faint smile lines or forehead texture, and slightly more settled facial contours.
- Hair can show mildly changed styling and a more established, confident look.
- Clothing should feel like a believable mature version of the person: clearer taste, more settled silhouette, still contemporary."""
    if target_age < 50:
        return """AGE PROGRESSION DETAILS:
- The decade jump should be clearly visible at a glance while preserving identity.
- Add realistic signs of maturity: more visible smile lines, slight crow's feet, slightly fuller or more settled face shape, and modest skin texture changes.
- Hair can begin to show subtle graying or maturity in cut, texture or grooming when appropriate.
- Clothing should feel experienced, self-assured and age-appropriate, without becoming old-fashioned."""
    if target_age < 60:
        return """AGE PROGRESSION DETAILS:
- Show a strong but believable ten-year progression.
- Add clearer facial aging: deeper smile lines, visible crow's feet, more pronounced skin texture, neck and jaw maturity, and an overall more seasoned look.
- Hair may reasonably show partial graying, salt-and-pepper tones, or a mature cut depending on the person.
- Clothing should evolve into a polished, age-appropriate version of their style: contemporary, confident and realistic."""
    if target_age < 70:
        return """AGE PROGRESSION DETAILS:
- The person should unmistakably read as someone in their 60s.
- Show clear decade progression from their current age: visible silvering or graying hair is often appropriate, more evident facial lines, under-eye changes, softer skin elasticity, and a mature jaw/neck area.
- Preserve vitality and dignity; do not make them frail unless the source already suggests it.
- Clothing should look like a thoughtful, contemporary older-adult style: clean, age-appropriate, personal and believable, not dowdy and not artificially youthful."""
    return """AGE PROGRESSION DETAILS:
- The person should unmistakably read as an older adult ten years later.
- Show strong but respectful aging: gray/white hair when appropriate, visible facial lines, mature skin texture, and believable late-life facial structure changes.
- Preserve their spirit and recognizability; avoid caricature or frailty unless clearly implied by the source.
- Clothing should be age-appropriate, comfortable, contemporary and dignified."""

ACTION_LABELS = {
    "direction": "talk to someone and clarify direction",
    "work": "try a real workplace experience",
    "startup": "turn an idea into a small experiment",
    "local": "join a local action",
    "civic": "volunteer or participate in a public issue",
    "global": "apply for an exchange or overseas learning opportunity",
}

def select_recommendations(direction, action):
    main = dict(PROGRAMS[direction]["primary"])
    if action in PROGRAMS and action != direction:
        second = dict(PROGRAMS[action]["primary"])
    else:
        second = dict(PROGRAMS[direction]["secondary"])
    if second["name"] == main["name"]:
        second = dict(PROGRAMS[direction]["secondary"])
    return [main, second]

def build_prompt(direction, place, life, action, keep_text, current_age, wardrobe):
    p = PROGRAMS[direction]
    keep_text = (keep_text or "好奇心").strip()[:80]
    target_age = current_age + 10
    age_notes = age_guidance(current_age, target_age)
    return f"""Edit the uploaded portrait into a photorealistic editorial photograph of THE SAME PERSON approximately ten years from the time the source portrait was taken.

IDENTITY — MUST PRESERVE:
- Preserve the person's recognizable identity, ethnicity, facial geometry, eyes, nose, mouth, skin tone and overall likeness.
- The participant says they are currently {current_age} years old. Render them as a believable approximately {target_age}-year-old version of the same person.
- Age them by ONE DECADE only. Use life-stage-appropriate maturation: if they are a teenager, become a plausible young adult; if they are in their 20s, look naturally in their 30s; if in their 30s, naturally in their 40s, and so on.
- The ten-year change must be VISIBLE. The person should not look the same age as the source photo.
- Do not over-age them, but also do not keep them frozen in time. If {target_age} is in their 50s, 60s or older, show clearly believable signs of that age range.
- Keep realistic skin texture, hair, facial proportions and body proportions. Use believable aging rather than beauty retouching.
{age_notes}

FUTURE DIRECTION:
The person chose this direction: “{p['label']}”.
Visualize that future through this scene: {p['scene']}.
{PLACE_SCENES.get(place, PLACE_SCENES['unknown'])}

TAIWAN / NANTOU LOCATION RULES:
- When the scene is local, it must visually read as Taiwan, with Nantou or central Taiwan as the first choice.
- Use believable Taiwanese streets, low-rise buildings, arcades, workshops, community spaces, subtropical vegetation, foothills, farms or mountain landscapes when relevant.
- Avoid mainland-China visual cues: no PRC city landmarks, no simplified-Chinese signage, no generic ancient-China streets, no palace gates, paifang tourist sets, hutong-like scenery or red-lantern theme-park aesthetics.
- Do not add readable signage or text at all; let architecture, landscape and daily-life details establish place.

DESIRED DAILY LIFE:
{LIFE_SCENES.get(life, LIFE_SCENES['learning'])}

FIRST STEP THEY WOULD TAKE TODAY:
They said they would first “{ACTION_LABELS.get(action, 'take a practical first step')}”. Reflect this subtly through plausible objects, setting or activity, without turning the image into an advertisement.

PERSONAL VALUE TO KEEP:
The participant wrote that they hope to keep “{keep_text}”. Express that quality subtly through expression, body language, objects or atmosphere. Do not write the words into the image.

CLOTHING — MAKE THIS RESULT VISUALLY DISTINCT:
Dress the person in this specific contemporary wardrobe direction: {wardrobe}.
Preserve the person's apparent gender expression and personal vibe from the reference photo unless the chosen clothing naturally evolves it.
Do NOT default to the same AI outfit repeatedly. Each generation should feel like a genuinely different contemporary styling direction, not merely the same outfit in another color. Vary silhouette, layering, fabric, footwear, accessories and hair/grooming together. In particular, avoid the habitual beige shirt + olive chore jacket + dark work apron combination unless the scene truly requires it.
Clothing should feel contemporary ten years in the future but plausible, wearable and not sci-fi. Draw inspiration from the diversity of current independent fashion, contemporary streetwear, modern tailoring, knitwear, technical outdoor wear, art-school styling, denim, sport-luxe and refined everyday dress — without copying any brand logo or runway costume.
- Let clothing maturity evolve with age: a 67-year-old should usually not be styled exactly like their 57-year-old self. Show a believable evolution in silhouette, grooming, styling confidence and age-appropriate detail while still feeling like the same person.

VISUAL STYLE:
- Taiwanese contemporary documentary/editorial photography.
- Warm, hopeful, intelligent, human and believable.
- Important: at a quick glance, the image should convincingly read as the same person ten years older.
- Natural available light, realistic lens depth, subtle cinematic color, vertical half-body portrait.
- The environment should tell a story, with enough context around the person for a polished personal portrait.
- Avoid making every person pose at a desk or hold a mug; vary body language and activity to suit the scene.

AVOID:
- No text, captions, logos, watermarks, UI or poster graphics in the generated photo.
- No sci-fi, cyberpunk, holograms, robots or fantasy technology.
- Do not equate success with suits, luxury cars, mansions, skyscraper offices or wealth.
- No exaggerated glamour retouching.
- No extra limbs, distorted hands or duplicate foreground people.

The final image should feel like a believable photograph someone might actually take of this same person at age {target_age} ten years from now."""

def parse_form(content_type, body):
    raw = (f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n").encode() + body
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    fields, files = {}, {}
    if not msg.is_multipart(): return fields, files
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name: continue
        filename = part.get_filename(); payload = part.get_payload(decode=True) or b""
        if filename:
            files[name] = {"filename": filename, "content_type": part.get_content_type() or "application/octet-stream", "data": payload}
        else:
            charset = part.get_content_charset() or "utf-8"; fields[name] = payload.decode(charset, errors="replace")
    return fields, files

def multipart_body(fields, file_field, filename, content_type, file_bytes):
    boundary = "----WOWFutureMe" + uuid.uuid4().hex; chunks = []
    def add(s): chunks.append(s.encode("utf-8") if isinstance(s, str) else s)
    for k,v in fields.items():
        add(f"--{boundary}\r\n"); add(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'); add(str(v)); add("\r\n")
    add(f"--{boundary}\r\n"); safe_name = filename.replace('"','')
    add(f'Content-Disposition: form-data; name="{file_field}"; filename="{safe_name}"\r\n'); add(f"Content-Type: {content_type}\r\n\r\n"); add(file_bytes); add("\r\n"); add(f"--{boundary}--\r\n")
    return boundary, b"".join(chunks)

def _response_text(payload):
    if isinstance(payload.get("output_text"), str) and payload["output_text"].strip():
        return payload["output_text"].strip()
    for item in payload.get("output", []) or []:
        for content in item.get("content", []) or []:
            if content.get("type") == "output_text" and content.get("text"):
                return str(content["text"]).strip()
    return ""

def validate_portrait(api_key, photo):
    mime = photo.get("content_type") or "image/jpeg"
    data_url = f"data:{mime};base64," + base64.b64encode(photo["data"]).decode("ascii")
    prompt = """You are validating a photo for a future-self portrait generator. Check the ACTUAL uploaded image, not what could be imagined from it. A valid reference must contain exactly ONE real human person with a clearly visible face large enough to preserve identity. Reject landscapes, objects, pets, illustrations, mannequins, statues, screenshots, empty rooms, photos with no human, group photos, or images where the only face is tiny, hidden, heavily blurred, masked, or impossible to identify. Return exactly ONE label and nothing else: VALID_ONE_PERSON, NO_PERSON, MULTIPLE_PEOPLE, or FACE_TOO_UNCLEAR."""
    payload = {
        "model": VISION_MODEL,
        "input": [{"role": "user", "content": [
            {"type": "input_text", "text": prompt},
            {"type": "input_image", "image_url": data_url, "detail": "low"}
        ]}],
        "reasoning": {"effort": "none"},
        "max_output_tokens": 20,
        "store": False,
        "text": {"verbosity": "low"}
    }
    data = json.dumps(payload).encode("utf-8")
    req = urlrequest.Request(VISION_API_URL, data=data, method="POST")
    req.add_header("Authorization", f"Bearer {api_key}")
    req.add_header("Content-Type", "application/json")
    try:
        with urlrequest.urlopen(req, timeout=90) as resp:
            result = json.loads(resp.read().decode("utf-8"))
    except HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        try: detail = json.loads(detail).get("error", {}).get("message", detail)
        except Exception: pass
        raise RuntimeError(f"人物照片檢查失敗（OpenAI API {e.code}）：{detail}")
    except URLError as e:
        raise RuntimeError(f"人物照片檢查時無法連線到 OpenAI API：{e.reason}")
    text = _response_text(result).upper()
    for label in ("VALID_ONE_PERSON", "MULTIPLE_PEOPLE", "FACE_TOO_UNCLEAR", "NO_PERSON"):
        if label in text:
            return label
    raise RuntimeError("人物照片檢查沒有得到可辨識的結果，請再試一次。")

def call_openai(api_key, photo, prompt):
    fields = {"model": MODEL, "prompt": prompt, "size": "1024x1536", "quality": QUALITY}
    boundary, data = multipart_body(fields, "image[]", photo["filename"] or "portrait.jpg", photo["content_type"] or "image/jpeg", photo["data"])
    req = urlrequest.Request(API_URL, data=data, method="POST"); req.add_header("Authorization", f"Bearer {api_key}"); req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}"); req.add_header("Content-Length", str(len(data)))
    try:
        with urlrequest.urlopen(req, timeout=240) as resp: payload = json.loads(resp.read().decode("utf-8"))
    except HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        try: detail = json.loads(detail).get("error",{}).get("message",detail)
        except Exception: pass
        raise RuntimeError(f"OpenAI API {e.code}: {detail}")
    except URLError as e: raise RuntimeError(f"無法連線到 OpenAI API：{e.reason}")
    if not payload.get("data") or not payload["data"][0].get("b64_json"): raise RuntimeError("OpenAI 沒有回傳圖片資料")
    return payload["data"][0]["b64_json"]



JOB_QUEUE = queue.Queue(maxsize=MAX_QUEUE_LENGTH)
JOBS = {}
ACTIVE_DEVICE_JOBS = {}
JOBS_LOCK = threading.RLock()

ACTIVE_STATUSES = {"queued", "validating", "generating"}


def now_ts():
    return time.time()


def friendly_error(message):
    msg = str(message)
    low = msg.lower()
    if "billing" in low or "quota" in low:
        return "OpenAI API 額度或付款設定需要檢查。ChatGPT Plus 與 API 費用是分開的。"
    if "verification" in low:
        return "OpenAI API 組織可能尚未完成 Image API 所需驗證。"
    if "rate" in low and "limit" in low or "429" in low:
        return "目前圖片生成請求較多，系統已嘗試重試但仍達到 API 限制，請稍後再試。"
    return msg[:500]


def queued_position(job_id):
    with JOBS_LOCK:
        queued = sorted(
            (j for j in JOBS.values() if j.get("status") == "queued"),
            key=lambda x: x.get("created_at", 0),
        )
        for i, job in enumerate(queued, start=1):
            if job["id"] == job_id:
                return i
    return 0


def public_job(job):
    data = {
        "id": job["id"],
        "status": job["status"],
        "stage": job.get("stage", ""),
        "created_at": job.get("created_at"),
        "updated_at": job.get("updated_at"),
    }
    if job["status"] == "queued":
        data["position"] = queued_position(job["id"])
    if job["status"] == "done":
        if job.get("simulated"):
            data["simulated"] = True
        else:
            result = dict(job.get("result") or {})
            result.pop("image_b64", None)
            result["image"] = f"/api/jobs/{job['id']}/image"
            result["download_url"] = f"/api/jobs/{job['id']}/image?download=1"
            data["result"] = result
    if job["status"] == "error":
        data["error"] = job.get("error", "生成失敗，請再試一次。")
    return data


def set_job(job_id, **updates):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            return None
        job.update(updates)
        job["updated_at"] = now_ts()
        return job


def create_job(payload, device_id, simulated=False, simulate_seconds=3.0):
    device_id = (device_id or "").strip()[:120]
    if not device_id:
        raise ValueError("裝置識別資訊遺失，請重新整理頁面後再試。")
    with JOBS_LOCK:
        existing_id = ACTIVE_DEVICE_JOBS.get(device_id)
        if existing_id:
            existing = JOBS.get(existing_id)
            if existing and existing.get("status") in ACTIVE_STATUSES:
                return existing, True
        if JOB_QUEUE.full():
            raise OverflowError("目前排隊人數已滿，請稍後再試。")
        job_id = uuid.uuid4().hex
        job = {
            "id": job_id,
            "device_id": device_id,
            "status": "queued",
            "stage": "已進入未來實驗排隊",
            "created_at": now_ts(),
            "updated_at": now_ts(),
            "payload": payload,
            "simulated": simulated,
            "simulate_seconds": float(simulate_seconds),
        }
        JOBS[job_id] = job
        ACTIVE_DEVICE_JOBS[device_id] = job_id
        try:
            JOB_QUEUE.put_nowait(job_id)
        except queue.Full:
            JOBS.pop(job_id, None)
            if ACTIVE_DEVICE_JOBS.get(device_id) == job_id:
                ACTIVE_DEVICE_JOBS.pop(device_id, None)
            raise OverflowError("目前排隊人數已滿，請稍後再試。")
        return job, False


def retryable_call(fn, attempts=3):
    last = None
    for i in range(attempts):
        try:
            return fn()
        except Exception as exc:
            last = exc
            low = str(exc).lower()
            retryable = any(x in low for x in ("429", "rate", "500", "502", "503", "temporarily", "timeout"))
            if not retryable or i == attempts - 1:
                raise
            time.sleep((4, 10, 18)[min(i, 2)])
    raise last


def worker_loop(worker_no):
    while True:
        job_id = JOB_QUEUE.get()
        try:
            with JOBS_LOCK:
                job = JOBS.get(job_id)
            if not job:
                continue
            if job.get("simulated"):
                set_job(job_id, status="generating", stage=f"模擬工作中（Worker {worker_no}）")
                time.sleep(max(0.5, min(15.0, job.get("simulate_seconds", 3.0))))
                set_job(job_id, status="done", stage="模擬完成", payload=None)
                continue

            payload = job.get("payload") or {}
            photo = payload["photo"]
            api_key = os.environ.get("OPENAI_API_KEY", "").strip()
            if not api_key:
                raise RuntimeError("尚未設定 OpenAI API Key。")

            set_job(job_id, status="validating", stage="正在確認照片裡有一位清楚的人物")
            validation = retryable_call(lambda: validate_portrait(api_key, photo), attempts=3)
            if validation == "NO_PERSON":
                raise ValueError("這張照片裡沒有偵測到清楚的人物。請改選一張有『一位真人、臉部清楚可見』的照片。")
            if validation == "MULTIPLE_PEOPLE":
                raise ValueError("這張照片看起來有不只一位人物。為了讓 AI 保留正確的臉，請改用只有一位人物的照片。")
            if validation == "FACE_TOO_UNCLEAR":
                raise ValueError("人物的臉太小、太糊或被遮住了。請換一張正臉較清楚、光線較好的照片。")

            set_job(job_id, status="generating", stage="正在把現在的選擇推演成十年後")
            wardrobe = build_wardrobe_profile(payload["current_age"])
            prompt = build_prompt(
                payload["direction"], payload["place"], payload["life"], payload["action"],
                payload["keep"], payload["current_age"], wardrobe
            )
            image64 = retryable_call(lambda: call_openai(api_key, photo, prompt), attempts=3)
            p = PROGRAMS[payload["direction"]]
            result = {
                "image_b64": image64,
                "direction": p["label"],
                "keep": payload["keep"],
                "current_age": payload["current_age"],
                "future_age": payload["current_age"] + 10,
                "recommendations": select_recommendations(payload["direction"], payload["action"]),
            }
            # Drop the uploaded photo from server memory as soon as the result is ready.
            set_job(job_id, status="done", stage="完成", result=result, payload=None)
        except ValueError as exc:
            set_job(job_id, status="error", stage="照片或回答需要調整", error=str(exc), payload=None)
        except Exception as exc:
            set_job(job_id, status="error", stage="生成失敗", error="圖片生成失敗：" + friendly_error(exc), payload=None)
        finally:
            JOB_QUEUE.task_done()


def cleanup_loop():
    while True:
        time.sleep(60)
        cutoff = now_ts() - JOB_TTL_SECONDS
        with JOBS_LOCK:
            stale = [jid for jid, j in JOBS.items() if j.get("status") in ("done", "error") and j.get("updated_at", 0) < cutoff]
            for jid in stale:
                device_id = JOBS[jid].get("device_id")
                JOBS.pop(jid, None)
                if device_id and ACTIVE_DEVICE_JOBS.get(device_id) == jid:
                    ACTIVE_DEVICE_JOBS.pop(device_id, None)


def start_background_workers():
    for i in range(GENERATION_WORKERS):
        threading.Thread(target=worker_loop, args=(i + 1,), daemon=True, name=f"wow-worker-{i+1}").start()
    threading.Thread(target=cleanup_loop, daemon=True, name="wow-cleanup").start()


def metrics_payload():
    with JOBS_LOCK:
        counts = {"queued": 0, "validating": 0, "generating": 0, "done": 0, "error": 0}
        for job in JOBS.values():
            status = job.get("status")
            if status in counts:
                counts[status] += 1
    return {
        "ok": True,
        "workers": GENERATION_WORKERS,
        "max_queue": MAX_QUEUE_LENGTH,
        "queue_size": JOB_QUEUE.qsize(),
        "jobs": counts,
        "uptime_seconds": int(now_ts() - STARTED_AT),
        "model": MODEL,
        "vision_model": VISION_MODEL,
        "load_test_enabled": ENABLE_LOAD_TEST,
    }


def check_admin(handler):
    return bool(ADMIN_TOKEN) and secrets.compare_digest(handler.headers.get("X-Admin-Token", ""), ADMIN_TOKEN)


class Handler(BaseHTTPRequestHandler):
    server_version = "WOWFutureMe/19.0"

    def log_message(self, fmt, *args):
        sys.stdout.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))
        sys.stdout.flush()

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        super().end_headers()

    def send_json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def serve_file(self, filename, content_type):
        path = BASE_DIR / filename
        if not path.exists():
            self.send_error(404)
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def serve_job_image(self, job_id, download=False):
        with JOBS_LOCK:
            job = JOBS.get(job_id)
            result = (job or {}).get("result") or {}
            image64 = result.get("image_b64") if job and job.get("status") == "done" else None
        if not image64:
            return self.send_json({"error": "圖片不存在或已逾時清除，請重新生成。"}, 404)
        try:
            data = base64.b64decode(image64)
        except Exception:
            return self.send_json({"error": "圖片資料損毀，請重新生成。"}, 500)
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "private, max-age=900")
        if download:
            self.send_header("Content-Disposition", 'attachment; filename="WOW-FUTURE-ME.png"')
        else:
            self.send_header("Content-Disposition", 'inline; filename="WOW-FUTURE-ME.png"')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            return self.serve_file("index.html", "text/html; charset=utf-8")
        if path == "/admin.html":
            return self.serve_file("admin.html", "text/html; charset=utf-8")
        if path == "/api/health":
            data = metrics_payload()
            data["has_key"] = bool(os.environ.get("OPENAI_API_KEY", "").strip())
            return self.send_json(data)
        if path.startswith("/api/jobs/") and path.endswith("/image"):
            parts = [x for x in path.split("/") if x]
            if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs" and parts[3] == "image":
                return self.serve_job_image(parts[2], "download=1" in self.path)
        if path.startswith("/api/jobs/"):
            job_id = path.rsplit("/", 1)[-1]
            with JOBS_LOCK:
                job = JOBS.get(job_id)
                payload = public_job(job) if job else None
            if not payload:
                return self.send_json({"error": "找不到這個生成任務，可能已逾時清除。請重新開始。"}, 404)
            return self.send_json(payload)
        if path == "/api/admin/metrics":
            if not check_admin(self):
                return self.send_json({"error": "Unauthorized"}, 401)
            return self.send_json(metrics_payload())
        self.send_error(404)

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/jobs":
            return self.handle_create_job()
        if path == "/api/admin/simulate-job":
            return self.handle_simulate_job()
        self.send_error(404)

    def handle_create_job(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0 or length > MAX_UPLOAD:
            return self.send_json({"error": "上傳內容過大或為空，請使用 20MB 以下照片。"}, 413)
        ct = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in ct:
            return self.send_json({"error": "上傳格式不正確。"}, 400)
        try:
            body = self.rfile.read(length)
            fields, files = parse_form(ct, body)
            direction = fields.get("direction", "")
            place = fields.get("place", "")
            life = fields.get("life", "")
            action = fields.get("action", "")
            keep = fields.get("keep", "")
            age_raw = fields.get("age", "")
            device_id = fields.get("device_id", "")
            photo = files.get("photo")
            try:
                current_age = int(age_raw)
            except Exception:
                raise ValueError("請先填寫現在的年紀。")
            if current_age < 10 or current_age > 90:
                raise ValueError("年紀請填 10～90 歲之間的數字。")
            if direction not in PROGRAMS:
                raise ValueError("請先回答第 2 題。")
            if place not in PLACE_SCENES:
                raise ValueError("請先回答第 3 題。")
            if life not in LIFE_SCENES:
                raise ValueError("請先回答第 4 題。")
            if action not in PROGRAMS:
                raise ValueError("請先回答第 5 題。")
            if not keep.strip():
                raise ValueError("請先回答第 6 題。")
            if not photo or not photo["data"]:
                raise ValueError("請先拍照或從相簿選一張單人照片。")
            if not (photo.get("content_type") or "").startswith("image/"):
                raise ValueError("請上傳 JPG、PNG、HEIC 等照片檔。")
            payload = {
                "photo": photo,
                "current_age": current_age,
                "direction": direction,
                "place": place,
                "life": life,
                "action": action,
                "keep": keep.strip()[:80],
            }
            job, existing = create_job(payload, device_id)
            code = 200 if existing else 202
            return self.send_json({"job_id": job["id"], "status": job["status"], "position": queued_position(job["id"]), "existing": existing}, code)
        except OverflowError as exc:
            return self.send_json({"error": str(exc)}, 503)
        except ValueError as exc:
            return self.send_json({"error": str(exc)}, 400)
        except Exception as exc:
            return self.send_json({"error": "送出任務失敗：" + friendly_error(exc)}, 500)

    def handle_simulate_job(self):
        if not ENABLE_LOAD_TEST:
            return self.send_json({"error": "Load test endpoint disabled"}, 404)
        if not check_admin(self):
            return self.send_json({"error": "Unauthorized"}, 401)
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length > 16384:
            return self.send_json({"error": "Body too large"}, 413)
        try:
            raw = self.rfile.read(length) if length else b"{}"
            data = json.loads(raw.decode("utf-8") or "{}")
            seconds = max(0.5, min(15.0, float(data.get("seconds", 3))))
            device_id = str(data.get("device_id") or ("loadtest-" + uuid.uuid4().hex))
            job, existing = create_job({}, device_id, simulated=True, simulate_seconds=seconds)
            return self.send_json({"job_id": job["id"], "status": job["status"], "position": queued_position(job["id"]), "existing": existing}, 202)
        except OverflowError as exc:
            return self.send_json({"error": str(exc)}, 503)
        except Exception as exc:
            return self.send_json({"error": str(exc)}, 400)


start_background_workers()

if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"WOW！未來任意門正式版已啟動：{HOST}:{PORT}｜workers={GENERATION_WORKERS}｜max_queue={MAX_QUEUE_LENGTH}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

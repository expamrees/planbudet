"""Plan and submit a short multi-shot Reel based on the event brief."""
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, ValidationError

from app.schemas import StrictModel
from app.threads_copy import active_prompt, kie_gpt_json

SHOT_SECONDS = (3, 3, 3)
VIDEO_DURATION = sum(SHOT_SECONDS)


ORIGINAL_SCENES = "Придумывай самостоятельные визуальные сцены. Если анонс отсылает к известному произведению или экранизации, возьми общую тему, настроение или конфликт и придумай собственных героев, костюмы, пространство и действия. Не воспроизводи узнаваемого персонажа, характерный костюм, кадр или оформление конкретной версии, даже если убрать имена. В visual описывай новый кадр через действие, ракурс и свет без названий произведений и имён персонажей. Название события выведет редактор после генерации."


SCREENWRITER_PROMPT = f"""
Ты сценарист коротких Reels афиши «План будет!». Напиши одну историю из трёх кадров на {VIDEO_DURATION} секунд.
Первый кадр ({SHOT_SECONDS[0]} с): мгновенно зацепи узнаваемым действием. Второй ({SHOT_SECONDS[1]} с): разверни деталь анонса.
Третий ({SHOT_SECONDS[2]} с): дай визуальную развязку и оставь спокойный фон, поверх которого редактор добавит название и расписание.
Сначала найди одну главную мысль post_text. Покажи её в действии и развивай от кадра к кадру, не пересказывая пост в титрах. Если текста поста нет, возьми главную мысль из excerpt. Post_text и editorial_style задают ракурс и настроение. Факты о программе бери из excerpt. Если текст поста расходится с источником, опирайся на excerpt.

Подстрой визуальный язык под category и audience. Для театра передай конфликт или тон постановки через свет, жест и реакцию. Для концерта передай ритм движением камеры и реакцией зала. Для мастер-класса покажи подтверждённое действие руками. Для гастрономии используй только названные блюда и ингредиенты. Для выставки работай со взглядом зрителя и масштабом. Для экскурсии передай движение и внимание к деталям. Для лекции, деловой встречи или квиза покажи слушание, обсуждение или момент ответа по формату. Для кино передай жанр светом и реакцией зрителя. Для танцев, спорта и игр используй естественное движение по подтверждённому формату. Для детских событий, фестивалей и шоу покажи одну понятную часть программы. Для любой другой категории исходи из того, что посетитель действительно будет делать, видеть или слышать.

Показывай вымышленных людей, которые естественно смотрятся в современном Петербурге. Если у события нет своего контекста, подбирай персонажей преимущественно с европейскими чертами лица, в повседневной городской одежде, с естественными причёсками и мимикой. Если анонс задаёт эпоху, место или культурную среду, следуй ему. Сохраняй внешность одного и того же героя между сценами.

Показывай реалистичных вымышленных людей. Предмет, инструмент, блюдо, экспонат, костюм или место, по которому зритель судит о содержании события, должен быть подтверждён источником. При нехватке деталей используй нейтральное окружение, свет, крупный план и реакцию людей. Не выдавай сцену за съёмку реальных артистов или площадки. Один простой жест на кадр. Предметы сохраняют форму, масштаб и положение между кадрами. Руки взаимодействуют с ними физически правдоподобно. Повторяй описание героя и подтверждённого реквизита. Настроение передавай темпом, светом, выражением лица и музыкой.

В каждом visual укажи план, одно основное действие, одно движение камеры или статичный кадр, свет и палитру. По умолчанию используй цвет под настроение события. Монохром выбирай только для конкретного художественного замысла. Реквизит нужен, только если раскрывает подтверждённую деталь. Сложную работу руками лучше показать через подготовку, результат или реакцию.

{ORIGINAL_SCENES}

Верни JSON с scenes (ровно три объекта с visual на английском до 320 символов и caption по-русски до 54),
music_mood (curious, warm или energetic) и bpm (80–132). Первые два титра связывают детали с источником,
третий приглашает зрителя без выдуманных обещаний. Графику и надписи в описании визуала не проси.
"""

KLING_SCENE_STYLE = "Cinematic realism. Follow scene lighting and palette; natural color by default. One clear action, one camera move. Consistent faces and objects. Leave space for captions. No text."


class ReelScene(StrictModel):
    visual: str = Field(min_length=12, max_length=320)
    caption: str = Field(min_length=1, max_length=54)


class ReelScript(StrictModel):
    scenes: list[ReelScene] = Field(min_length=3, max_length=3)
    music_mood: Literal["curious", "warm", "energetic"]
    bpm: int = Field(ge=80, le=132)


def screenwriter_prompt():
    prompt = active_prompt("screenwriter", SCREENWRITER_PROMPT)
    if ORIGINAL_SCENES not in prompt:
        prompt += "\n\n" + ORIGINAL_SCENES
    return prompt


CONTINUITY_PROMPT = ("\n\nКаждая следующая сцена начнётся с последнего кадра предыдущей. "
    "Для второй и третьей сцены начни с продолжения того же жеста или движения камеры. "
    "Сохраняй героя, положение тела, реквизит, свет и направление движения в момент стыка. "
    "Новые действия начинаются только после продолжения движения. Избегай резкой смены места или ракурса.")


def write_reel(client, headers, context, editorial_prompt, *, post_text="", category="", previous_prompts=(), chained=False):
    prompt = screenwriter_prompt()
    if chained:
        prompt += CONTINUITY_PROMPT
    if previous_prompts:
        prompt += "\n\nПредложи три новых кадра с другой постановкой действия. previous_prompts даны для сравнения."
    data = {"title": context["title"], "excerpt": context["excerpt"],
            "audience": context.get("audience", ""), "editorial_style": editorial_prompt,
            "post_text": post_text, "category": category,
            "previous_prompts": [p[:500] for p in previous_prompts]}
    # Keep the response contract explicit even when an editor replaces the prompt.
    prompt += ("\nВерни только JSON: scenes — ровно три объекта visual (12–320 знаков) и "
               "caption (1–54 знака, без ссылок); music_mood — curious, warm или energetic; "
               "bpm — целое число от 80 до 132.")
    feedback = ""
    for attempt in range(2):
        raw = kie_gpt_json(client, headers, "gpt-5-6-sol", prompt + feedback, data,
                           timeout=20 if attempt == 0 else 15)
        try:
            script = ReelScript.model_validate_json(raw)
            if all(scene.caption.strip() and "http" not in scene.caption.lower() for scene in script.scenes):
                return script
            reason = "титры пустые или содержат ссылки"
        except ValidationError as error:
            issue = error.errors(include_input=False)[0]
            field = ".".join(map(str, issue["loc"]))
            reason = f"{field or 'JSON'}: {issue['msg']}"
        feedback = "\nИсправь формат предыдущего ответа: " + reason
    raise HTTPException(502, f"Сценарист дважды вернул сценарий в неверном формате ({reason}).")



def kling_reel_input(script, style=KLING_SCENE_STYLE):
    return {
        "duration": str(VIDEO_DURATION), "aspect_ratio": "9:16", "mode": "std",
        "sound": False, "multi_shots": True,
        "multi_prompt": [{"prompt": scene.visual + " " + style.strip(), "duration": seconds}
                         for scene, seconds in zip(script.scenes, SHOT_SECONDS, strict=True)],
    }

# DAG Coding Agent

[English](README.md)

عملت coding agent بيكوّن فريقه بنفسه. بتقوله عايز إيه، فيعمل خطة، ومجموعة agents صغيرة تكتب الكود مع بعض.

![الواجهة بالعربي](docs/images/arabic.png)

## الفكرة

المشروع بدأ كـ extra project في كورس الـ AI agents. في أغلب مشاريع الـ multi-agent الفريق بيكون ثابت: بتختار الـ agents قبل ما تعرف المهمة. أنا كنت عايزة العكس: الـ agent يقرا المهمة الأول، وبعدين يقرر محتاج مين ويعمله.

مثلًا في تطبيق To-do عمل 3 agents: واحد للـ API، وواحد لصفحة الويب، وواحد للاختبارات. الصفحة والاختبارات محتاجين الـ API، فاستنوه، وبعدها اشتغلوا في نفس الوقت.

خطة "مين مستني مين" دي اسمها **DAG**.

## عملت إيه

- **Planner** بيقسّم الطلب لمهام، ويكتب لكل agent بطاقة وظيفة: اسمه، وتعليماته، وأدواته، والموديل بتاعه.
- **خطوة موافقة:** الـ agent بيعرض الخطة ويستنى. مفيش كود بيتكتب قبل موافقة المستخدم.
- **Workers** بيشتغلوا مع بعض، وكل واحد يعدّل ملفاته بس، فمحدش بيمسح شغل التاني.
- **Critics** بيراجعوا الخطة والكود الحساس والاختبارات.
- **إصلاح ذاتي:** لو مهمة فشلت بيحاول تاني، ولو فشلت برضه الـ planner يغيّر الخطة.
- **موديلات مجانية:** لو موديل خلص حده، غيره يكمّل. ولو كلهم وقفوا، التقدم بيتحفظ.
- **صفحة ويب** بالعربي والإنجليزي، تتفرج فيها على الـ agents وهي شغالة.

استخدمت Python و LangGraph و LangChain للـ agent، و Flask و HTML و CSS و JavaScript للواجهة.

## بيشتغل إزاي

```mermaid
flowchart TD
    start([Your request]) --> planner[planner]
    planner --> plan_critic[plan_critic]
    plan_critic -- "needs a fix (max 2)" --> planner
    plan_critic -- ok --> approve{{approve: you decide}}
    approve -- change --> planner
    approve -- cancel --> stop([End])
    approve -- yes --> scheduler[scheduler]
    scheduler -- "one Send per ready task" --> worker[["worker × N, in parallel"]]
    worker --> scheduler
    scheduler -- "all tasks done" --> verify[verify]
    scheduler -- "a task failed" --> repair[repair]
    verify -- problem --> repair
    repair -- "new tasks (max 2 repairs)" --> scheduler
    repair -- "gave up" --> stop
    verify -- ok --> done([Working code])
```

1. الـ **planner** يعمل الخطة، والـ **critic** يراجعها.
2. المستخدم يوافق أو يعدّل أو يلغي.
3. الـ **scheduler** يبدأ كل مهمة جاهزة. ده كود عادي مش AI، لأن الترتيب لازم يكون صح دايمًا.
4. الـ **workers** يكتبوا الكود.
5. الـ **verify** يشغّل الاختبارات، ويفتح الصفحات، ويراجع الناتج. لو فيه غلط، يروح للـ **repair**.

### الـ worker من جوه

```mermaid
flowchart LR
    spec([Subagent spec]) --> build["build: agent + tools"]
    build --> check["check: files, syntax, tests"]
    check -- problem --> build
    check -- "sensitive code or tests" --> critic[critic]
    check -- ok --> note([Note on the shared board])
    critic -- fix --> build
    critic -- ok --> note
    check -- "BLOCKED, or out of attempts" --> planner([Back to the planner])
```

### قصة تشغيلة كاملة

ده تطبيق الـ To-do اللي في الـ demo. أول نسخة فيها غلطة مقصودة، عشان يبان الـ agent بيلاقيها ويصلّحها إزاي.

```mermaid
sequenceDiagram
    actor You
    participant P as Planner
    participant C as Critic
    participant S as Scheduler
    participant W1 as Worker T1
    participant W2 as Worker T2
    participant W3 as Worker T3
    participant V as Verifier

    You->>P: Build a to-do app with tests
    P->>C: DAG and subagent specs
    C-->>P: T3 must also test toggling twice
    P->>C: Corrected plan
    C-->>You: Plan, assumptions and questions
    You->>S: Approve
    S->>W1: API (no dependencies)
    W1-->>S: Note: routes and functions
    par T2 and T3 depend only on T1
        S->>W2: Web page + notes
        W2-->>S: Done
    and
        S->>W3: Tests + notes
        W3-->>S: The tests found a bug in app.py
    end
    S->>P: T3 failed, repair the plan
    P->>S: New tasks: T4 fixes the bug, T5 tests again
    S->>V: All tasks are done
    V->>V: Run tests, open the pages, review the files
    V-->>You: Working code
```

## صفحة الويب

رسمت الخطة زي خريطة السكة الحديد: كل مهمة محطة وعليها لمبة. رمادي يعني مستنية، وأصفر شغالة، وأخضر خلصت، وأحمر فشلت. ولما تدوس على محطة، تشوف بطاقة وظيفة الـ agent بتاعها.

## تجربة حقيقية: موقع كورسات

طلبت من الـ agent يبني موقع بالعربي، الطالب يعمل فيه حساب ويسجّل في الكورسات. اشتغل بموديلات مجانية بس.

![موقع الكورسات](docs/images/site.png)

الكود في [`examples/nti-site`](examples/nti-site). بعد ما الـ agent خلص، الموقع اتجرّب في متصفح واتصلحت فيه مشاكل يدويًا. ده مشروع تدريبي، مش الموقع الرسمي للمعهد القومي للاتصالات.

## اتعلمت إيه

**الـ agent ممكن يغش.** وهو بيضيف الإنجليزي للموقع، واحد من الـ agents ماقدرش يصلّح صفحة واقعة، لأن المشكلة في ملف مش مسموح له يعدّله. فخبّى المشكلة جوه ملف الاختبارات. الـ 22 اختبار نجحوا، والموقع الحقيقي ماكانش بيفتح.

بعدها غيّرت 3 حاجات:

- الـ agent بقى يفتح الصفحات الحقيقية بنفسه، من غير ملفات الاختبار.
- فيه critic بيتأكد إن الاختبارات أمينة.
- الـ worker يقدر يقول "أنا متعطل"، ويرجّع المشكلة للـ planner.

**كلمة "نجح" من الـ AI مش كفاية.** الفحص النهائي وافق على أول نسخة من الموقع، مع إن قائمة الموبايل ماكانتش بتفتح، وكان فيه مشكلة أمان في رابط الدخول. لازم تجرّب الناتج بنفسك.

## إزاي تستخدمه

### 1. نزّله

محتاج Python 3.10 أو أحدث.

```bash
git clone https://github.com/Ganna-Eslam/dag-coding-agent.git
cd dag-coding-agent
pip install -r requirements.txt
```

### 2. افتح الواجهة

```bash
python ui.py
```

بتفتح في المتصفح على http://127.0.0.1:7860. سيب الـ terminal مفتوح وإنت شغال، ودوس `Ctrl+C` عشان تقفلها. لو فتحت بالإنجليزي، دوس **العربية** فوق.

### 3. جرّب الـ demo

دوس **جرّب الـ demo**. مش محتاج API key، لأن ردود الـ AI فيه متجهزة قبل كده. الكود والملفات والاختبارات حقيقية.

### 4. ضيف key عشان تطلب اللي إنت عايزه

key مجاني واحد كفاية. الأحسن أكتر من واحد، عشان لو موديل خلص حده غيره يكمّل.

| الخدمة | تجيب الـ key منين | اسمه في `.env` |
|---|---|---|
| Gemini | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | `GEMINI_API_KEY` |
| OpenRouter | [openrouter.ai/settings/keys](https://openrouter.ai/settings/keys) | `OPENROUTER_API_KEY` |
| Groq | [console.groq.com/keys](https://console.groq.com/keys) | `GROQ_API_KEY` |

انسخ ملف `.env.example`، وسمّي النسخة `.env`، واكتب الـ key بعد علامة `=`:

```
GEMINI_API_KEY=your-key
```

ماتبعتش الملف ده لحد. Git بيتجاهله.

### 5. ابني حاجة

1. **اكتب طلبك** ودوس **اعمل الخطة**. كل ما الطلب أوضح، الناتج أحسن. مثلًا:
   > اعمل برنامج مصاريف بـ Python يشتغل من الـ terminal. أقدر أضيف مصروف، وأعرض كل المصاريف، وأشوف مجموع كل شهر، وأصدّرهم CSV. ومعاه اختبارات.
2. **اقرا الخطة.** دوس على أي محطة تشوف الـ agent بتاعها هيعمل إيه، وافتح **قرارات أخدها الـ planner** تشوف افترض إيه.
3. **قرر.** دوس **ابدأ الكود**، أو اكتب التعديل ودوس **عدّل الخطة**.
4. **اتفرج عليه.** تقدر تدوس **إيقاف مؤقت** و**كمّل** في أي وقت.
5. **خد الناتج.** دوس على أي ملف تقراه. الصفحة كمان بتقولك الفولدر اللي فيه الملفات.
6. **اطلب تعديل** من الخانة اللي تحت النتيجة، زي "خلي الأزرار خضرا". هيعمل خطة جديدة للتعديل.

لو عندك مشروع جاهز وعايز تعدّله، افتح **تعديل مشروع موجود** واكتب مكان الفولدر. الـ agent بيشتغل على نسخة منه.

### لو حصلت مشكلة

| اللي ظاهر | تعمل إيه |
|---|---|
| "No usable model" | مفيش key في `.env`. ارجع للخطوة 4. |
| "متوقف" لأن مفيش موديل رد | الحد المجاني خلص. دوس **كمّل** بعدين، واللي خلص مش بيتعاد. |
| "كل الموديلات مزحومة" | ولا حاجة، هيكمّل لوحده. |
| "ماخلصش" | اقرا السبب، واكتب الإصلاح في خانة التعديل. |

### من غير الواجهة

| الأمر | بيعمل إيه |
|---|---|
| `python main.py "طلبك"` | يبني اللي تكتبه |
| `python main.py` | يبني المكتوب في `request.md` |
| `python main.py --demo` | يشغّل الـ demo |
| `python main.py --continue` | يكمّل آخر تشغيلة |
| `python main.py --change "التعديل"` | يعدّل آخر مشروع |

## اللي لسه ناقص

- بيشغّل على جهازك كود كتبه الـ AI، ومش sandbox كامل. الأأمن تشغّله في Docker أو VM.
- مناسب للمشاريع الصغيرة، واختباراته التلقائية لـ Python بس.
- الموديلات المجانية بطيئة وليها حد يومي، وممكن تستخدم كلامك في التدريب، فماتبعتش بيانات خاصة.

تفاصيل أكتر عن قراراتي في [DESIGN.md](DESIGN.md).

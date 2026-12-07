"""Original Vietnamese Grammar curriculum for S9-BE-03; no database side effects.

The 5/10 split belongs to this versioned manifest, not to all future lessons.
Choice helpers put the authored answer first; the compiler rotates positions
and assigns local option IDs deterministically, balancing the correct IDs.
"""
from typing import Any


def choice(kind: str, prompt: str, right: str, wrong1: str, wrong2: str, why: str,
           sentence: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "options": [{"id": f"o{i}", "text": value} for i, value in enumerate((right, wrong1, wrong2), 1)],
        "correctOptionId": "o1",
    }
    if sentence is not None:
        payload["sentence"] = sentence
    return {"type": kind, "prompt": prompt, "payload": payload, "explanation": why}


def mc(prompt: str, right: str, wrong1: str, wrong2: str, why: str) -> dict[str, Any]:
    return choice("multiple_choice", prompt, right, wrong1, wrong2, why)


def correction(wrong: str, right: str, wrong1: str, wrong2: str, why: str) -> dict[str, Any]:
    return choice("sentence_correction", "Sửa câu sai: " + wrong, right, wrong1, wrong2, why)


def completion(sentence: str, right: str, wrong1: str, wrong2: str, why: str,
               instruction: str = "Chọn phương án hoàn thành câu đúng ngữ pháp.") -> dict[str, Any]:
    return choice("sentence_completion", instruction,
                  right, wrong1, wrong2, why, sentence)


def blank(sentence: str, answers: list[str], why: str, instruction: str) -> dict[str, Any]:
    return {"type": "fill_blank", "prompt": instruction,
            "payload": {"sentence": sentence, "wordBank": None, "acceptedAnswers": answers},
            "explanation": why}


LESSONS = [
    {
        "key": "present-simple", "level_order": 1, "order_index": 1, "title": "Present Simple",
        "explanation": """## Khi nào dùng?
Hiện tại đơn diễn tả **thói quen, việc lặp lại** và **sự thật**. Các câu trong bài nói về sinh hoạt, gia đình và học tập: *I read every evening* là việc tôi thường làm, không nhất thiết đang làm lúc nói.

## Khẳng định với động từ thường
- **I/you/we/they + động từ nguyên mẫu**: *We live in Hanoi.*
- **He/she/it + động từ thêm -s/-es**: *She walks to school.* Tên một người như *Lan* cũng dùng nhóm này.
- Thường thêm **-s**; sau *-ch, -sh, -ss, -x* thường thêm **-es**: *watch → watches*. *Go → goes; do → does; have → has*.
- Phụ âm + **y** đổi thành **-ies**: *study → studies*. Nguyên âm + y chỉ thêm s: *play → plays*.

## Phủ định và câu hỏi
- **I/you/we/they + do not (don't) + động từ nguyên mẫu**.
- **He/she/it + does not (doesn't) + động từ nguyên mẫu**.
- Hỏi: **Do/Does + chủ ngữ + động từ nguyên mẫu?** Trả lời ngắn: *Yes, I do. / No, she doesn't.*

## Tránh lỗi thường gặp
Sau **does/doesn't**, không thêm s vào động từ: *Does she like music?*, không phải *Does she likes music?* Động từ **be** có mẫu riêng *am/is/are*, không ghép *do/does* theo các mẫu trên.

Các cụm *every day, on Mondays, usually* giúp hiểu ngữ cảnh. Chúng không phải phép đoán thì máy móc: hãy đọc cả câu. Bài này tập trung động từ thường ở hiện tại đơn, chưa học mọi cách dùng của hiện tại.""",
        "example": """## Thói quen và sự thật
- I **read** with my sister every evening. — Tôi đọc sách cùng chị gái mỗi tối.
- My brother **plays** football on Sundays. — Anh trai tôi chơi bóng đá vào Chủ nhật.
- Water **boils** at 100°C at sea level. — Nước sôi ở 100°C tại mực nước biển.

## Đổi dạng động từ
- Lan **studies** English after school. — Lan học tiếng Anh sau giờ học.
- My dad **has** a small garden. — Bố tôi có một khu vườn nhỏ.

## Phủ định và câu hỏi
- We **don't eat** breakfast at school. — Chúng tôi không ăn sáng ở trường.
- He **doesn't watch** TV before class. — Cậu ấy không xem TV trước giờ học.
- **Does** your sister **like** music? **Yes, she does.** — Chị của bạn thích âm nhạc không? Có.""",
        "practice": [
            mc("Chọn câu nói đúng về thói quen của một người chị.", "My sister reads every night.", "My sister read every night.", "My sister reading every night.", "My sister là ngôi thứ ba số ít, nên read thêm s thành reads."),
            completion("Nam ___ to school every morning.", "walks", "walk", "walking", "Nam là một người; câu khẳng định hiện tại đơn dùng walks."),
            correction("He don't play chess.", "He doesn't play chess.", "He doesn't plays chess.", "He don't plays chess.", "He dùng doesn't; động từ sau đó giữ nguyên play."),
            blank("I ___ English after dinner. (study)", ["study"], "Với I, dùng động từ nguyên mẫu study.", "Chia động từ trong ngoặc ở hiện tại đơn."),
            blank("___ she like cats?", ["Does"], "Câu hỏi với she bắt đầu bằng Does; like không thêm s.", "Điền Do hoặc Does."),
        ],
        "quiz": [
            mc("Chọn câu hiện tại đơn đúng với chủ ngữ They.", "They live near our school.", "They lives near our school.", "They living near our school.", "They dùng động từ nguyên mẫu live."),
            mc("Chọn câu hỏi đúng về sở thích của bố.", "Does your dad like tea?", "Does your dad likes tea?", "Do your dad like tea?", "Your dad là ngôi thứ ba số ít; dùng Does và like nguyên mẫu."),
            completion("My mother ___ breakfast at home every day.", "has", "have", "having", "Have đổi thành has với my mother trong câu khẳng định."),
            completion("We ___ watch TV before school.", "don't", "doesn't", "isn't", "We dùng do not, viết tắt là don't, trước động từ thường watch."),
            correction("Lan study English on Fridays.", "Lan studies English on Fridays.", "Lan studys English on Fridays.", "Lan studying English on Fridays.", "Lan là số ít; study kết thúc bằng phụ âm + y nên đổi thành studies."),
            correction("Does Tom watches cartoons?", "Does Tom watch cartoons?", "Do Tom watches cartoons?", "Does Tom watching cartoons?", "Sau Does, động từ watch trở về nguyên mẫu."),
            blank("She ___ her homework after dinner. (do)", ["does"], "Do đổi thành does với she trong câu khẳng định.", "Chia động từ trong ngoặc ở hiện tại đơn."),
            blank("My brother ___ football on Saturdays. (play)", ["plays"], "Play có nguyên âm trước y nên giữ y và thêm s: plays.", "Chia động từ trong ngoặc ở hiện tại đơn."),
            blank("___ your friends walk to school?", ["Do"], "Your friends là số nhiều nên dùng Do.", "Điền Do hoặc Does."),
            blank("He ___ eat fish.", ["does not", "doesn't", "doesn’t"], "He dùng does not hoặc doesn't; eat giữ nguyên.", "Điền dạng phủ định của do ở hiện tại đơn; dùng dạng đầy đủ hoặc viết tắt."),
        ],
    },
    {
        "key": "articles", "level_order": 1, "order_index": 2, "title": "Articles",
        "explanation": """## A và an: một đối tượng chưa xác định
Dùng **a/an** trước danh từ đếm được số ít khi giới thiệu một người hoặc vật chưa được xác định với người nghe: *I have a bike.* Không dùng a/an trực tiếp trước danh từ số nhiều hoặc danh từ không đếm được như *water*.

## Nghe âm đầu, không chỉ nhìn chữ
- **a** đứng trước âm phụ âm: *a book, a student*. *A university* dùng a vì university bắt đầu bằng âm /j/ như âm đầu của *you*.
- **an** đứng trước âm nguyên âm: *an apple, an orange*. *An hour* dùng an vì h không được phát âm.
- Nếu có tính từ ở giữa, xét âm đầu của **từ đứng ngay sau mạo từ**: *a red apple*, nhưng *an old bike*.

## The: người nghe biết đối tượng nào
Dùng **the** khi ngữ cảnh đã xác định người/vật: đã nhắc trước đó hoặc cả hai người đều biết đang nói đến vật nào. *I see a dog. The dog is small.* Lần đầu giới thiệu dùng a; lần sau nói đúng con chó ấy dùng the. *Please close the door* phù hợp khi cả hai biết cánh cửa đang nói tới.

## Tránh nhầm lẫn
Không chọn an chỉ vì nhìn thấy chữ nguyên âm, và không dùng the cho mọi danh từ. Khi nói chung về số nhiều hoặc chất liệu, thường không cần mạo từ: *Books are useful. I drink water.* Tuy nhiên, nói về một nhóm hoặc lượng cụ thể có thể dùng the: *the books on my desk*. Bài này luyện những ngữ cảnh rõ, chưa bao quát tất cả tên riêng và thành ngữ.""",
        "example": """## Giới thiệu một người hoặc vật
- My aunt is **a teacher**. — Dì tôi là giáo viên.
- I want **an apple**. — Tôi muốn một quả táo.
- He has **an old bag**. — Cậu ấy có một chiếc cặp cũ.

## Chú ý âm đầu
- She studies at **a university**. — Cô ấy học ở một trường đại học.
- The trip takes **an hour**. — Chuyến đi mất một giờ.

## Đối tượng đã rõ
- I bought **a notebook**. **The notebook** is blue. — Tôi mua một quyển vở. Quyển vở ấy màu xanh.
- Please open **the window next to you**. — Hãy mở cửa sổ bên cạnh bạn.

## Nói chung
- **Dogs** need water. — Chó cần nước.
- **The dogs in this photo** are mine. — Những con chó trong bức ảnh này là của tôi.""",
        "practice": [
            mc("Chọn cụm đúng khi nói một quả cam chưa xác định.", "an orange", "a orange", "an oranges", "Orange bắt đầu bằng âm nguyên âm và là danh từ số ít trong cụm này."),
            completion("This is ___ new book. I bought it today.", "a", "an", "the", "Sách được giới thiệu lần đầu, chưa xác định với người nghe; new bắt đầu bằng âm phụ âm nên dùng a.", "Giới thiệu lần đầu một quyển sách chưa xác định với người nghe. Chọn a, an hoặc the."),
            correction("She is a engineer.", "She is an engineer.", "She is an engineers.", "She is a engineers.", "Engineer bắt đầu bằng âm nguyên âm; nói một kỹ sư dùng an engineer."),
            blank("We waited for ___ hour.", ["an"], "Hour có h câm, bắt đầu bằng âm nguyên âm nên dùng an.", "Điền a hoặc an."),
            blank("I saw a cat. ___ cat was black.", ["The"], "Câu thứ hai nói lại đúng con mèo đã nhắc nên dùng the.", "Điền a, an hoặc the."),
        ],
        "quiz": [
            mc("Cụm nào dùng a/an đúng theo âm đầu?", "a university", "an university", "a hour", "University bắt đầu bằng âm /j/, còn hour có h câm."),
            mc("Chọn câu đúng khi nói chung về nước uống.", "I drink water every day.", "I drink a water every day.", "I drink an water every day.", "Water là danh từ không đếm được trong ngữ cảnh này; không dùng a/an trực tiếp."),
            completion("Mai has ___ umbrella in her bag.", "an", "a", "the", "Chiếc ô chưa xác định được giới thiệu lần đầu; umbrella bắt đầu bằng âm nguyên âm nên dùng an.", "Giới thiệu lần đầu một chiếc ô chưa xác định với người nghe. Chọn a, an hoặc the."),
            completion("I bought a pen. ___ pen is in my bag.", "The", "An", "A", "Pen đã được nhắc đến nên khi nói lại đúng chiếc bút ấy dùng the.", "Nói lại đúng chiếc bút vừa nhắc. Chọn a, an hoặc the."),
            correction("It is an red apple.", "It is a red apple.", "It is a red apples.", "It is an red apples.", "Xét âm đầu của red, không xét apple ở phía sau; red cần a."),
            correction("My uncle is an teacher.", "My uncle is a teacher.", "My uncle is a teachers.", "My uncle is an teachers.", "Teacher bắt đầu bằng âm phụ âm và ở số ít nên dùng a teacher."),
            blank("She has ___ blue schoolbag.", ["a"], "Blue bắt đầu bằng âm phụ âm nên dùng a.", "Điền a hoặc an."),
            blank("He eats ___ egg for breakfast.", ["an"], "Egg bắt đầu bằng âm nguyên âm nên dùng an.", "Điền a hoặc an."),
            blank("There is a dog outside. ___ dog has a red collar.", ["The"], "Câu sau xác định lại con chó vừa nhắc nên dùng the.", "Điền a, an hoặc the."),
            blank("This is ___ old photo of my family.", ["an"], "Old bắt đầu bằng âm nguyên âm; dùng an old photo.", "Điền a hoặc an."),
        ],
    },
    {
        "key": "present-continuous", "level_order": 2, "order_index": 1, "title": "Present Continuous",
        "explanation": """## Hành động đang diễn ra
Hiện tại tiếp diễn giúp nói việc đang xảy ra lúc nói hoặc tình huống tạm thời quanh hiện tại: *I am reading now.* Với việc tạm thời, hành động không nhất thiết diễn ra đúng giây đang nói: *We are staying with our aunt this week.*

## Cấu trúc
- Khẳng định: **chủ ngữ + am/is/are + V-ing**. *I am; he/she/it is; you/we/they are*.
- Phủ định: **chủ ngữ + am/is/are + not + V-ing**. Có thể viết *isn't, aren't*; với I dùng *I'm not*.
- Câu hỏi: **Am/Is/Are + chủ ngữ + V-ing?** Trả lời ngắn: *Yes, she is. / No, they aren't.*

## Thêm -ing
Thường thêm **-ing**: *read → reading*. Với nhiều động từ tận cùng bằng e câm, bỏ e rồi thêm ing: *write → writing, make → making*. Với động từ một âm tiết kết thúc bằng một chữ nguyên âm rồi một chữ phụ âm, thường gấp đôi phụ âm cuối: *sit → sitting, run → running*. Không gấp đôi w, x, y; *play → playing*, không phải *playying*. *Wait* có hai chữ nguyên âm liền nhau nên dùng *waiting*. *Lie → lying* là dạng cần nhớ; động từ nhiều âm tiết còn cần xét trọng âm.

## So với hiện tại đơn
Hiện tại đơn nêu thói quen: *She walks to school every day*. Hiện tại tiếp diễn nêu việc đang diễn ra: *She is walking to school now*. Đọc cả ngữ cảnh, không chỉ tìm một từ khóa.

## Lỗi dễ mắc
Đừng bỏ am/is/are hoặc bỏ -ing: cần *He is working*, không phải *He working* hay *He is work*. Động từ chỉ trạng thái như **know, want, like** thường không dùng dạng tiếp diễn khi diễn tả trạng thái thông thường: *I know the answer.* Những cách dùng đặc biệt sẽ học ở bài nâng cao.""",
        "example": """## Đang xảy ra và tạm thời
- I **am reading** a story now. — Tôi đang đọc một câu chuyện.
- They **are staying** with their grandparents this week. — Tuần này họ đang ở tạm nhà ông bà.

## Phủ định và câu hỏi
- My sister **isn't sleeping**; she is studying. — Chị tôi không ngủ; chị đang học.
- **Are** the children **playing** outside? — Bọn trẻ có đang chơi bên ngoài không?
- **Is** Nam **writing** an email? **Yes, he is.** — Nam đang viết email à? Đúng vậy.

## Dạng -ing và sự khác biệt
- The baby **is sitting** on the floor. — Em bé đang ngồi trên sàn.
- I usually **walk**, but today I **am taking** the bus. — Tôi thường đi bộ, nhưng hôm nay tôi đang đi xe buýt.
- I **want** a drink. — Tôi muốn uống gì đó. Đây là trạng thái mong muốn, thường không dùng am wanting.""",
        "practice": [
            mc("Chọn câu đúng về việc đang xảy ra lúc này.", "She is reading now.", "She reading now.", "She is read now.", "Hiện tại tiếp diễn cần is và reading với she."),
            completion("Look! The children ___ playing in the garden.", "are", "is", "am", "The children là số nhiều nên dùng are trước playing."),
            correction("I am write a message.", "I am writing a message.", "I writing a message.", "I is writing a message.", "Sau am cần writing; write bỏ e rồi thêm ing."),
            blank("He is ___ on a chair now. (sit)", ["sitting"], "Sit gấp đôi t rồi thêm ing thành sitting.", "Điền dạng -ing của động từ trong ngoặc."),
            blank("___ you listening to me?", ["Are"], "Câu hỏi với you đảo Are lên đầu câu.", "Điền Am, Is hoặc Are."),
        ],
        "quiz": [
            mc("Chọn câu đúng về tình huống tạm thời trong tuần này.", "We are staying with our aunt this week.", "We is staying with our aunt this week.", "We staying with our aunt this week.", "We cần are; tình huống ở tạm được diễn đạt bằng are staying."),
            mc("Chọn câu đúng với know khi nói về trạng thái biết đáp án.", "I know the answer.", "I am knowing the answer.", "I is knowing the answer.", "Know ở nghĩa biết một thông tin thường dùng hiện tại đơn, không dùng tiếp diễn."),
            completion("Listen! A bird ___ singing outside.", "is", "are", "am", "A bird là số ít nên dùng is trước singing."),
            completion("I ___ wearing my school uniform today.", "am", "is", "are", "Chủ ngữ I đi với am."),
            correction("They are play in the park.", "They are playing in the park.", "They is playing in the park.", "They playing in the park.", "They cần are và động từ playing có -ing."),
            correction("Is she make dinner now?", "Is she making dinner now?", "Does she making dinner now?", "Is she makes dinner now?", "Câu hỏi tiếp diễn dùng Is she + V-ing; make đổi thành making."),
            blank("My brother is ___ in the pool now. (swim)", ["swimming"], "Swim gấp đôi m rồi thêm ing: swimming.", "Điền dạng -ing của động từ trong ngoặc."),
            blank("They are ___ for the bus. (wait)", ["waiting"], "Wait thêm ing thành waiting; không gấp đôi t trong từ này.", "Điền dạng -ing của động từ trong ngoặc."),
            blank("She is ___ a letter at the moment. (write)", ["writing"], "Write bỏ e câm rồi thêm ing thành writing.", "Điền dạng -ing của động từ trong ngoặc."),
            blank("The boys ___ playing football now.", ["are not", "aren't", "aren’t"], "The boys dùng are not hoặc aren't để tạo câu phủ định tiếp diễn.", "Điền dạng phủ định của be ở hiện tại; dùng dạng đầy đủ hoặc viết tắt."),
        ],
    },
    {
        "key": "past-simple", "level_order": 2, "order_index": 2, "title": "Past Simple",
        "explanation": """## Một việc đã kết thúc
Quá khứ đơn kể hành động hoặc tình huống đã kết thúc trong quá khứ: *We visited our cousins last Sunday.* Thời điểm có thể nói rõ như *yesterday, last week, two days ago* hoặc đã được hiểu trong câu chuyện. Không phải câu quá khứ nào cũng bắt buộc có một cụm thời gian.

## Câu khẳng định
Với động từ thường, dùng **chủ ngữ + dạng quá khứ**. Động từ có quy tắc thường thêm **-ed**: *walk → walked; visit → visited*. Tận cùng bằng e chỉ thêm d: *live → lived*. Với phụ âm + y, đổi y thành i rồi thêm ed: *study → studied*; *play → played* giữ y vì trước y là nguyên âm.

Một số động từ thường gặp là bất quy tắc: **go → went, eat → ate, see → saw, have → had**. Không tạo *goed* hay *eated*. Dạng quá khứ của các động từ thường này dùng cho cả I, he, she, we và they.

## Phủ định và câu hỏi
- **Chủ ngữ + did not (didn't) + động từ nguyên mẫu**: *She didn't go.*
- **Did + chủ ngữ + động từ nguyên mẫu?**: *Did you see him?*
- Trả lời ngắn: *Yes, I did. / No, I didn't.*

## Be có mẫu riêng
Quá khứ của be là **was** với I/he/she/it và **were** với you/we/they. Phủ định dùng *wasn't/weren't*; câu hỏi đảo was/were: *Were you tired?* Không dùng *did* trong mẫu be này.

## Lỗi thường gặp
Sau did/didn't, đưa động từ về nguyên mẫu: *Did she eat?*, không phải *Did she ate?* Đừng nhầm câu khẳng định *She went* với phủ định *She didn't go*. Đọc ngữ cảnh và chú ý dạng bất quy tắc.""",
        "example": """## Việc đã xong
- We **visited** our cousins last Sunday. — Chủ nhật trước chúng tôi đã thăm anh chị em họ.
- Lan **studied** at home yesterday. — Hôm qua Lan đã học ở nhà.
- He **went** to the library after lunch. — Cậu ấy đã đến thư viện sau bữa trưa.
- I **ate** noodles for breakfast yesterday. — Hôm qua tôi đã ăn mì vào bữa sáng.

## Phủ định và câu hỏi
- She **didn't buy** a new bag. — Cô ấy đã không mua cặp mới.
- **Did** you **see** the rainbow? **Yes, I did.** — Bạn có thấy cầu vồng không? Có.

## Was và were
- I **was** tired after the trip. — Tôi đã mệt sau chuyến đi.
- They **weren't** at home last night. — Tối qua họ không ở nhà.
- **Were** you happy with the result? — Bạn có vui với kết quả đó không?""",
        "practice": [
            mc("Chọn câu quá khứ đơn đúng.", "We visited our aunt yesterday.", "We visit our aunt yesterday.", "We visiting our aunt yesterday.", "Hành động đã xong hôm qua dùng visited."),
            completion("Nam ___ to the park last Sunday.", "went", "goed", "goes", "Go có dạng quá khứ bất quy tắc là went, không phải goed."),
            correction("Did she watched the film?", "Did she watch the film?", "Did she watches the film?", "Did she watching the film?", "Sau Did, động từ watch phải ở nguyên mẫu."),
            blank("I ___ my room yesterday. (clean)", ["cleaned"], "Clean là động từ có quy tắc, thêm ed thành cleaned.", "Chia động từ trong ngoặc ở quá khứ đơn."),
            blank("They ___ at school yesterday. (be)", ["were"], "They dùng were trong câu khẳng định quá khứ của be.", "Chia be ở quá khứ đơn, dạng khẳng định."),
        ],
        "quiz": [
            mc("Chọn câu phủ định đúng về hôm qua.", "He didn't play tennis yesterday.", "He didn't played tennis yesterday.", "He doesn't played tennis yesterday.", "Phủ định quá khứ dùng didn't + play nguyên mẫu."),
            mc("Chọn câu hỏi quá khứ đúng với be.", "Were you tired after the walk?", "Did you were tired after the walk?", "Was you tired after the walk?", "You dùng were; câu hỏi với be đảo Were lên đầu, không thêm did."),
            completion("She ___ her grandmother two days ago.", "visited", "visits", "visiting", "Two days ago đặt việc thăm trong quá khứ đã kết thúc; dùng visited."),
            completion("Did they ___ breakfast at home yesterday?", "eat", "ate", "eating", "Sau Did, eat ở dạng nguyên mẫu dù câu nói về quá khứ."),
            correction("I goed to the zoo last week.", "I went to the zoo last week.", "I goes to the zoo last week.", "I going to the zoo last week.", "Dạng quá khứ của go là went."),
            correction("She didn't saw the bus.", "She didn't see the bus.", "She didn't sees the bus.", "She didn't seeing the bus.", "Sau didn't cần see nguyên mẫu, không dùng saw."),
            blank("We ___ a good time at the picnic. (have)", ["had"], "Have có dạng quá khứ bất quy tắc là had.", "Chia động từ trong ngoặc ở quá khứ đơn."),
            blank("Lan ___ for the test yesterday. (study)", ["studied"], "Study có phụ âm trước y; dạng quá khứ là studied.", "Chia động từ trong ngoặc ở quá khứ đơn."),
            blank("___ you visit your uncle last weekend?", ["Did"], "Câu hỏi với visit ở quá khứ dùng Did; visit giữ nguyên.", "Điền trợ động từ do ở quá khứ đơn."),
            blank("I ___ go to the beach yesterday.", ["did not", "didn't", "didn’t"], "Phủ định quá khứ dùng did not hoặc didn't + go.", "Điền dạng phủ định của do ở quá khứ đơn; dùng dạng đầy đủ hoặc viết tắt."),
        ],
    },
    {
        "key": "future", "level_order": 3, "order_index": 1, "title": "Future: Will and Going to",
        "explanation": """## Chọn cách diễn đạt theo ý nghĩa
Tiếng Anh có nhiều cách nói về tương lai. Bài này tập trung **will** và **be going to**, không xem chúng là hai nhãn thay thế được trong mọi tình huống.

## Will + động từ nguyên mẫu
Will thường dùng cho quyết định ngay lúc nói, lời đề nghị giúp, lời hứa và dự đoán theo suy nghĩ của người nói. *Your bag looks heavy. I'll carry it* là đề nghị giúp ngay lúc thấy chiếc túi.
- Khẳng định: **chủ ngữ + will + động từ nguyên mẫu**; *I'll = I will*.
- Phủ định: **will not + động từ nguyên mẫu**; *won't = will not*.
- Hỏi: **Will + chủ ngữ + động từ nguyên mẫu?** Không thêm to hoặc s sau will.

## Am/is/are going to + động từ nguyên mẫu
Dùng để diễn đạt ý định đã có trước lúc nói hoặc dự đoán nhấn mạnh bằng chứng hiện tại. *We are going to paint the room; we bought the paint yesterday* nêu kế hoạch có trước.
- Chọn **am/is/are** theo chủ ngữ, rồi **going to + động từ nguyên mẫu**.
- Phủ định đặt **not** sau be: *She isn't going to drive*.
- Hỏi bằng cách đảo be: *Are they going to join us?*

## Không biến xu hướng thành luật tuyệt đối
Cả **will** và **going to** đều có thể dự đoán. *Going to* thường làm nổi bật dấu hiệu đang thấy, còn *will* thường diễn đạt nhận định. Có ngữ cảnh dùng được cả hai với khác biệt về sắc thái; không phải mọi dự đoán đều chỉ dùng will. Vì vậy, bài tập cần nói rõ ý nghĩa hoặc mẫu cấu trúc đang luyện.

## Lỗi thường gặp
Không bỏ be trong going to: cần *He is going to study*. Không viết *will to go*, *will goes* hoặc *going to studying*. Các cách nói tương lai khác, như hiện tại tiếp diễn cho sắp xếp đã xác nhận, cũng tồn tại nhưng không phải trọng tâm bài này.""",
        "example": """## Quyết định và lời hứa
- The box is heavy. **I'll help** you carry it. — Hộp nặng quá. Mình sẽ giúp bạn mang nhé.
- I **will call** you after class, I promise. — Mình hứa sẽ gọi bạn sau giờ học.
- We **won't forget** your birthday. — Chúng mình sẽ không quên sinh nhật bạn.
- **Will** you **join** us? — Bạn sẽ tham gia cùng chúng mình chứ?

## Ý định có trước và bằng chứng
- We **are going to visit** our cousins; we planned it last week. — Chúng tôi định thăm anh chị em họ; chúng tôi đã lên kế hoạch tuần trước.
- Look at those dark clouds. It **is going to rain**. — Nhìn mây đen kìa. Trời sắp mưa.
- She **isn't going to drive** tonight. — Cô ấy không định lái xe tối nay.
- **Are** they **going to study** together? — Họ có định học cùng nhau không?

## Hai cách dự đoán
- I think our team **will win**. — Tôi nghĩ đội mình sẽ thắng.
- Với bằng chứng đang thấy, **is going to win** cũng có thể phù hợp. Cần xét ý nghĩa, không gán một mẫu duy nhất cho mọi dự đoán.""",
        "practice": [
            mc("Bạn vừa thấy bạn mình mang hộp nặng và muốn đề nghị giúp ngay. Chọn câu đúng.", "I'll carry the box for you.", "I will carrying the box for you.", "I will to carry the box for you.", "Đề nghị giúp ngay lúc nói thường dùng will; sau will là carry nguyên mẫu."),
            completion("I ___ call you after class.", "will", "will to", "wills", "Will đứng trước call nguyên mẫu; không thêm to hoặc s."),
            correction("She going to study tonight.", "She is going to study tonight.", "She are going to study tonight.", "She is going to studying tonight.", "She cần is; sau going to dùng study nguyên mẫu."),
            blank("They ___ going to paint their room next week.", ["are"], "They đi với are trong cấu trúc be going to.", "Điền am, is hoặc are."),
            blank("I ___ forget your birthday, I promise.", ["will not"], "Dạng phủ định đầy đủ của will là will not.", "Điền dạng phủ định đầy đủ của will; không viết tắt."),
        ],
        "quiz": [
            mc("Nhận định nào đúng về dự đoán tương lai?", "Will và going to đều có thể dùng; ngữ cảnh tạo khác biệt về sắc thái.", "Mọi dự đoán đều bắt buộc dùng will.", "Going to không bao giờ dùng để dự đoán.", "Cả hai đều có thể dự đoán; going to thường nhấn mạnh bằng chứng hiện tại, không phải quy tắc tuyệt đối."),
            mc("Câu nào nêu đúng một ý định đã có trước lúc nói?", "We are going to visit Hue; we planned it yesterday.", "We going to visit Hue; we planned it yesterday.", "We are going visit Hue; we planned it yesterday.", "Kế hoạch đã có trước phù hợp với are going to visit; hai câu còn lại thiếu thành phần."),
            completion("Look at the dark clouds. It ___ going to rain.", "is", "are", "am", "It cần is trong cấu trúc be going to; mây đen là bằng chứng hiện tại."),
            completion("I will ___ the book tomorrow.", "return", "returns", "to return", "Sau will luôn dùng return nguyên mẫu không to."),
            correction("Will he comes with us?", "Will he come with us?", "Will he to come with us?", "Will he coming with us?", "Trong câu hỏi Will he..., động từ vẫn là come nguyên mẫu."),
            correction("They aren't going to playing today.", "They aren't going to play today.", "They isn't going to play today.", "They aren't going play today.", "Sau going to cần play nguyên mẫu; they dùng aren't."),
            blank("___ she going to bring her guitar?", ["Is"], "Câu hỏi be going to với she bắt đầu bằng Is.", "Điền Am, Is hoặc Are."),
            blank("We ___ be late; we promise.", ["won't", "won’t"], "Dạng phủ định viết tắt của will là won't; will not đúng nghĩa nhưng bài này yêu cầu viết tắt.", "Điền dạng phủ định viết tắt của will."),
            blank("I am going to ___ the windows this weekend. (clean)", ["clean"], "Sau going to dùng clean nguyên mẫu.", "Điền đúng dạng của động từ trong ngoặc theo cấu trúc going to."),
            blank("___ you help me with this box?", ["Will"], "Câu hỏi theo mẫu được yêu cầu là Will you help me with this box?", "Điền trợ động từ will để tạo câu hỏi."),
        ],
    },
    {
        "key": "prepositions", "level_order": 3, "order_index": 2, "title": "Prepositions",
        "explanation": """## Thời gian: in, on, at
- **In** thường đi với tháng, năm và các phần trong ngày: *in April, in 2025, in the morning*.
- **On** thường đi với ngày trong tuần và ngày cụ thể: *on Tuesday, on 5 May*. Một buổi gắn với ngày cụ thể cũng dùng on: *on Monday morning*.
- **At** thường đi với giờ và một số cụm cố định: *at seven, at noon, at night*. Chú ý **at night**, không áp dụng máy móc mẫu in the morning.
- Thường **không thêm in/on/at** trước *last, next, this, every* khi các từ này xác định thời gian: *last Monday, next week, every morning*. Không viết *on last Monday* trong cách dùng này.

## Nơi chốn và vị trí
**In** diễn tả bên trong một không gian hoặc khu vực: *in a box, in Hanoi*. **On** diễn tả ở trên một bề mặt: *on the table*. **At** thường xem địa điểm như một điểm hoặc nơi diễn ra hoạt động: *at the bus stop, at school*.

*At the library* và *in the library* đều có thể đúng, tùy muốn nói địa điểm nói chung hay nhấn mạnh bên trong. Bài tập phải cho ngữ cảnh, không xem chúng luôn đối lập đúng/sai. Với phương tiện, thường nói **on the bus/train** nhưng **in a car/taxi**. Một số cụm có khác biệt vùng miền, chẳng hạn *at the weekend* và *on the weekend*; không dùng chúng để ép một đáp án duy nhất.

## Các cụm cần học cùng nhau
- **interested in**: quan tâm đến; **good at**: giỏi một hoạt động.
- **listen to**: nghe; **depend on**: phụ thuộc vào.
- **between** nêu vị trí ở giữa các đối tượng; **next to** là ở ngay bên cạnh. Cần đọc đầy đủ quan hệ vị trí.

Giới từ không luôn dịch từng từ từ tiếng Việt sang tiếng Anh. Hãy học cả cụm và đọc ngữ cảnh thời gian/nơi chốn trước khi chọn.""",
        "example": """## Thời gian
- Our club starts **at 4 p.m.** — Câu lạc bộ bắt đầu lúc 4 giờ chiều.
- We meet **on Fridays**. — Chúng tôi gặp nhau vào thứ Sáu.
- My birthday is **in October**. — Sinh nhật tôi vào tháng Mười.
- The shop opens **on Monday morning**. — Cửa hàng mở vào sáng thứ Hai.
- I sleep **at night** and study **in the morning**. — Tôi ngủ ban đêm và học buổi sáng.
- We visited Hue **last year**. — Chúng tôi đã thăm Huế năm ngoái; không thêm in trước last year.

## Nơi chốn
- The pencils are **in the box**. — Bút chì ở bên trong hộp.
- My book is **on the desk**. — Sách của tôi nằm trên mặt bàn.
- Please wait **at the bus stop**. — Hãy chờ ở điểm dừng xe buýt.
- We travelled **on a bus**, then **in a taxi**. — Chúng tôi đi xe buýt, sau đó đi taxi.

## Cụm thông dụng
- She is **interested in** music and **good at** singing. — Cô ấy thích âm nhạc và hát giỏi.
- I **listen to** podcasts. Our plan **depends on** the weather. — Tôi nghe podcast. Kế hoạch của chúng tôi phụ thuộc thời tiết.
- The cafe is **between** the bank and the library. — Quán cà phê nằm giữa ngân hàng và thư viện.""",
        "practice": [
            mc("Chọn cụm thời gian đúng.", "at half past six", "in half past six", "on half past six", "Giờ cụ thể dùng at: at half past six."),
            completion("Our English class is ___ Tuesdays.", "on", "in", "at", "Ngày trong tuần dùng on, kể cả số nhiều Tuesdays nói lịch lặp lại."),
            correction("She is interested on science.", "She is interested in science.", "She is interested at science.", "She is interested to science.", "Cụm đúng là interested in, không phải interested on/at/to."),
            blank("My birthday is ___ June.", ["in"], "Tên tháng đi với in.", "Điền in, on hoặc at."),
            blank("The keys are ___ the table. (trên mặt bàn, chạm mặt bàn)", ["on"], "On diễn tả ở trên và tiếp xúc với một bề mặt.", "Điền một trong ba giới từ in, on, at theo nghĩa trong ngoặc."),
        ],
        "quiz": [
            mc("Chọn câu diễn đạt đúng một việc vào thứ Hai tuần trước.", "We met last Monday.", "We met on last Monday.", "We met in last Monday.", "Không thêm on/in trước last Monday trong cụm thời gian này."),
            mc("Chọn cụm thời gian đúng theo cách dùng thông thường.", "at night", "on night", "in night", "At night là cụm cố định; in the morning là mẫu khác."),
            completion("The meeting begins ___ 9 a.m.", "at", "on", "in", "Một giờ cụ thể dùng at."),
            completion("Nam is good ___ solving puzzles.", "at", "in", "on", "Cụm good at đi với một hoạt động như solving puzzles."),
            correction("I listen music every evening.", "I listen to music every evening.", "I listen at music every evening.", "I listen on music every evening.", "Listen cần to trước đối tượng nghe: listen to music."),
            correction("The school opens in Monday morning.", "The school opens on Monday morning.", "The school opens at Monday morning.", "The school opens to Monday morning.", "Buổi sáng gắn với ngày cụ thể dùng on Monday morning."),
            blank("They moved to Hanoi ___ 2024.", ["in"], "Một năm cụ thể dùng in.", "Điền in, on hoặc at."),
            blank("The picnic depends ___ the weather.", ["on"], "Cụm depend on nghĩa là phụ thuộc vào.", "Điền in, on hoặc at để diễn tả 'phụ thuộc vào'."),
            blank("The cafe is ___ the bank and the library.", ["between"], "Between ... and ... diễn tả ở giữa hai địa điểm được nêu.", "Điền đúng một từ để diễn tả vị trí ở giữa hai địa điểm."),
            blank("I usually read ___ the morning.", ["in"], "Cụm in the morning dùng in; at night là trường hợp cần nhớ riêng.", "Điền in, on hoặc at."),
        ],
    },
]

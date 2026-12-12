package com.nhom21.english_learning_app.features.grammar

import com.nhom21.english_learning_app.domain.model.Answer
import com.nhom21.english_learning_app.domain.model.Question
import com.nhom21.english_learning_app.domain.model.QuestionContent
import com.nhom21.english_learning_app.domain.model.QuestionResult
import com.nhom21.english_learning_app.domain.model.TextOption

internal enum class GrammarFixture(val label: String) {
    MULTIPLE_CHOICE("Multiple Choice"),
    CORRECTION("Sentence Correction"),
    COMPLETION("Sentence Completion"),
    FILL_BLANK("Fill Blank"),
    WORD_BANK("Fill Blank · word bank"),
    UNKNOWN("Unsupported"),
    ;

    fun question(revision: Int = 0): Question {
        val (prompt, content) = when (this) {
            MULTIPLE_CHOICE -> "Chọn đáp án đúng. She ___ to school every day." to QuestionContent.MultipleChoice(
                listOf(TextOption("mc-go", "go"), TextOption("mc-goes", "goes"), TextOption("mc-going", "going")),
            )
            CORRECTION -> "Chọn câu đúng. She go to the library after school every Friday." to QuestionContent.SentenceCorrection(
                listOf(
                    TextOption("sc-go", "She go to the library after school every Friday to read with her friends."),
                    TextOption("sc-goes", "She goes to the library after school every Friday to read with her friends."),
                    TextOption("sc-going", "She going to the library after school every Friday to read with her friends."),
                ),
            )
            COMPLETION -> "Hoàn thành câu." to QuestionContent.SentenceCompletion(
                "They ___ at the park before lunch on Sundays.",
                listOf(TextOption("sp-play", "play football with their neighbours"), TextOption("sp-plays", "plays football")),
            )
            FILL_BLANK -> "Điền từ hoặc cụm từ còn thiếu." to QuestionContent.FillBlank(
                "He ___ breakfast at 7 a.m. before walking to school with his older sister.",
                wordBank = null,
            )
            WORD_BANK -> "Chọn từ trong danh sách để hoàn thành câu." to QuestionContent.FillBlank(
                "He ___ breakfast at 7 a.m.", wordBank = listOf("has", "have", "is having"),
            )
            UNKNOWN -> "Dạng câu hỏi mới" to QuestionContent.Unknown("future_kind")
        }
        return Question(name + "-" + revision, ordinal + 1, prompt, null, null, content)
    }

    fun feedback(question: Question, isCorrect: Boolean, includeExplanation: Boolean): QuestionResult {
        val answer = when (this) {
            MULTIPLE_CHOICE -> Answer.MultipleChoice("mc-goes")
            CORRECTION -> Answer.SentenceCorrection("sc-goes")
            COMPLETION -> Answer.SentenceCompletion("sp-play")
            FILL_BLANK, WORD_BANK -> Answer.FillBlank("has")
            UNKNOWN -> null
        }
        val explanation = if (!includeExplanation) null else when (this) {
            MULTIPLE_CHOICE, CORRECTION -> "She là ngôi thứ ba số ít. Dùng goes trong câu khẳng định ở thì hiện tại đơn. " +
                "Every day và every Friday diễn tả việc lặp lại. Khi viết về giờ học, bạn cũng có thể dùng mẫu này " +
                "với walks, reads hoặc studies. So sánh I go to school với She goes to school để thấy động từ thay đổi."
            COMPLETION -> "They là chủ ngữ số nhiều. Dùng động từ nguyên mẫu play trong câu khẳng định hiện tại đơn."
            FILL_BLANK, WORD_BANK -> "Dùng has với he, she hoặc it khi diễn tả một thói quen."
            UNKNOWN -> null
        }
        return QuestionResult(question.id, isCorrect, answer.takeUnless { isCorrect }, explanation)
    }
}

internal enum class GrammarFixtureMode(val label: String) {
    EDITABLE("Editable"),
    DISABLED("Disabled"),
    CHECKING("Checking"),
    CORRECT("Correct"),
    INCORRECT("Incorrect · explanation"),
    INCORRECT_NO_EXPLANATION("Incorrect · no explanation"),
    RETRY("Retry · hide answer"),
}

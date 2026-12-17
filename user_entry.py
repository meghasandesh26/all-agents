
from langdetect import detect, DetectorFactory, LangDetectException


class UserEntryAgent:

    # Make language detection consistent
    DetectorFactory.seed = 0

    # Supported Indian scheduled languages
    SUPPORTED_LANGUAGES = {
        "Assamese": "as",
        "Bengali": "bn",
        "Bodo": "brx",
        "Dogri": "doi",
        "Gujarati": "gu",
        "Hindi": "hi",
        "Kannada": "kn",
        "Kashmiri": "ks",
        "Konkani": "kok",
        "Maithili": "mai",
        "Malayalam": "ml",
        "Manipuri": "mni",
        "Marathi": "mr",
        "Nepali": "ne",
        "Odia": "or",
        "Punjabi": "pa",
        "Sanskrit": "sa",
        "Santali": "sat",
        "Sindhi": "sd",
        "Tamil": "ta",
        "Telugu": "te",
        "Urdu": "ur"
    }

    # Common English words for short-query detection
    ENGLISH_WORDS = {
        "the", "is", "are", "how", "what", "when",
        "where", "why", "does", "do", "can", "please",
        "tell", "about", "water", "crop", "farming",
        "need", "should", "weather", "rice", "paddy"
    }

    # ---------------------------------------------
    # AUTOMATIC LANGUAGE DETECTION
    # ---------------------------------------------

    def detect_language(self, user_query):

        if not user_query or not user_query.strip():
            return {
                "status": "error",
                "message": "Please enter your question."
            }

        try:
            query = user_query.strip()
            words = set(query.lower().split())

            # Check for common English words
            if words.intersection(self.ENGLISH_WORDS):
                language_code = "en"
            else:
                language_code = detect(query)

            # Get readable language name
            language_name = next(
                (
                    name
                    for name, code in self.SUPPORTED_LANGUAGES.items()
                    if code == language_code
                ),
                "English" if language_code == "en" else "Other"
            )

            return {
                "status": "success",
                "input_type": "text",
                "query": query,
                "language": language_code,
                "language_name": language_name,
                "language_source": "automatic"
            }

        except LangDetectException:
            return {
                "status": "error",
                "message": (
                    "Unable to detect the language. "
                    "Please enter a longer question."
                )
            }

    # ---------------------------------------------
    # MANUAL LANGUAGE SELECTION (BACKUP)
    # ---------------------------------------------

    def receive_text(self, user_query, selected_language):

        if not user_query or not user_query.strip():
            return {
                "status": "error",
                "message": "Please enter your question."
            }

        if selected_language not in self.SUPPORTED_LANGUAGES:
            return {
                "status": "error",
                "message": "Please select a supported language."
            }

        return {
            "status": "success",
            "input_type": "text",
            "query": user_query.strip(),
            "language": self.SUPPORTED_LANGUAGES[selected_language],
            "language_name": selected_language,
            "language_source": "manual"
        }

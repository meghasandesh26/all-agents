
import streamlit as st
import re
from utils.supabase_client import get_supabase_client


# --------------------------------------------------
# PHONE NUMBER VALIDATION
# --------------------------------------------------

def normalize_phone(phone):
    if not phone:
        return ""

    phone = str(phone).strip()

    if not phone.startswith("+"):
        return ""

    digits = "".join(
        char for char in phone
        if char.isdigit()
    )

    if len(digits) < 10 or len(digits) > 15:
        return ""

    return "+" + digits


# --------------------------------------------------
# FARMER REGISTRATION
# --------------------------------------------------

def register_farmer(full_name, email, password, phone):
    try:
        supabase = get_supabase_client()

        response = supabase.auth.sign_up({
            "email": email,
            "password": password,
            "options": {
                "data": {
                    "full_name": full_name,
                    "phone": phone
                }
            }
        })

        if not response.user:
            return {
                "status": "error",
                "message": "Registration failed."
            }

        if response.session:
            save_farmer_profile(response.user)

        return {
            "status": "success",
            "message": (
                "Registration successful! "
                "You can now log in using your email and password."
            )
        }

    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }


# --------------------------------------------------
# SAVE FARMER PROFILE
# --------------------------------------------------

def save_farmer_profile(user):
    supabase = get_supabase_client()

    user_data = user.user_metadata or {}

    existing = (
        supabase.table("farmer_profiles")
        .select("id")
        .eq("id", user.id)
        .limit(1)
        .execute()
    )

    if not existing.data:
        supabase.table("farmer_profiles").insert({
            "id": user.id,
            "full_name": user_data.get(
                "full_name", "Farmer"
            ),
            "phone": user_data.get("phone")
        }).execute()


# --------------------------------------------------
# EMAIL LOGIN
# --------------------------------------------------

def login_farmer(email, password):
    try:
        supabase = get_supabase_client()

        response = supabase.auth.sign_in_with_password({
            "email": email,
            "password": password
        })

        if response.user and response.session:

            save_farmer_profile(response.user)

            st.session_state["supabase_user"] = response.user
            st.session_state["supabase_session"] = response.session

            return {
                "status": "success",
                "message": "Login successful!"
            }

        return {
            "status": "error",
            "message": "Login failed."
        }

    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }


# --------------------------------------------------
# SEND PHONE CHANGE OTP
# --------------------------------------------------

def send_phone_change_otp(phone):
    try:
        supabase = get_supabase_client()

        if not st.session_state.get("supabase_user"):
            return {
                "status": "error",
                "message": "Please log in through your email first."
            }

        cleaned_phone = normalize_phone(phone)

        if not cleaned_phone:
            return {
                "status": "error",
                "message": "Enter a valid phone number with country code."
            }

        response = supabase.auth.update_user({
            "phone": cleaned_phone
        })

        return {
            "status": "success",
            "message": "Phone verification OTP requested successfully."
        }

    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }


# --------------------------------------------------
# VERIFY PHONE CHANGE OTP
# --------------------------------------------------

def verify_phone_change_otp(phone, token):
    try:
        supabase = get_supabase_client()

        pending_phone = st.session_state.get(
            "pending_phone_change"
        )

        cleaned_phone = normalize_phone(phone)

        if not cleaned_phone or pending_phone != cleaned_phone:
            return {
                "status": "error",
                "message": "Please request an OTP for this number first."
            }

        response = supabase.auth.verify_otp({
            "phone": cleaned_phone,
            "token": token,
            "type": "phone_change"
        })

        user = response.user

        if not user:
            user_response = supabase.auth.get_user()
            user = user_response.user

        if not user:
            return {
                "status": "error",
                "message": "Phone verification could not be completed."
            }

        # Update the existing farmer profile
        supabase.table("farmer_profiles").update({
            "phone": cleaned_phone
        }).eq("id", user.id).execute()

        st.session_state["supabase_user"] = user

        if response.session:
            st.session_state["supabase_session"] = response.session

        st.session_state.pop(
            "pending_phone_change", None
        )

        return {
            "status": "success",
            "message": "Phone number verified and linked to your account."
        }

    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }


# --------------------------------------------------
# SEND PHONE LOGIN OTP
# --------------------------------------------------

def send_phone_login_otp(phone):
    try:
        supabase = get_supabase_client()

        cleaned_phone = normalize_phone(phone)

        if not cleaned_phone:
            return {
                "status": "error",
                "message": "Enter a valid phone number with country code."
            }

        # Prevent automatic registration of new phone users
        response = supabase.auth.sign_in_with_otp({
            "phone": cleaned_phone,
            "options": {
                "should_create_user": False
            }
        })

        st.session_state["pending_phone_login"] = cleaned_phone

        return {
            "status": "success",
            "message": (
                "Login OTP requested successfully. "
                "Please check your registered mobile number."
            )
        }

    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }


# --------------------------------------------------
# VERIFY PHONE LOGIN OTP
# --------------------------------------------------

def verify_phone_login_otp(phone, token):
    try:
        supabase = get_supabase_client()

        cleaned_phone = normalize_phone(phone)

        pending_phone = st.session_state.get(
            "pending_phone_login"
        )

        if not cleaned_phone or pending_phone != cleaned_phone:
            return {
                "status": "error",
                "message": "Please request a login OTP for this number first."
            }

        # Verify the SMS OTP and create a Supabase session
        response = supabase.auth.verify_otp({
            "phone": cleaned_phone,
            "token": token,
            "type": "sms"
        })

        user = response.user
        session = response.session

        if not user or not session:
            return {
                "status": "error",
                "message": "Phone login verification failed."
            }

        # Check whether this authenticated user has a farmer profile
        profile_response = (
            supabase.table("farmer_profiles")
            .select("id, phone")
            .eq("id", user.id)
            .limit(1)
            .execute()
        )

        if not profile_response.data:
            supabase.auth.sign_out()

            return {
                "status": "error",
                "message": (
                    "No AgriAgent farmer profile is linked "
                    "to this phone number. Please register first."
                )
            }

        saved_phone = normalize_phone(
            profile_response.data[0].get("phone")
        )

        if saved_phone != cleaned_phone:
            supabase.auth.sign_out()

            return {
                "status": "error",
                "message": (
                    "This number is not the verified mobile number "
                    "saved in your farmer profile."
                )
            }

        # Store the authenticated user and session
        st.session_state["supabase_user"] = user
        st.session_state["supabase_session"] = session

        st.session_state.pop(
            "pending_phone_login", None
        )

        return {
            "status": "success",
            "message": "Phone login successful!"
        }

    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }


# --------------------------------------------------
# LOGOUT
# --------------------------------------------------

def logout_farmer():
    try:
        supabase = get_supabase_client()

        supabase.auth.sign_out()

        st.session_state.pop("supabase_user", None)
        st.session_state.pop("supabase_session", None)
        st.session_state.pop("pending_phone_change", None)
        st.session_state.pop("pending_phone_login", None)

        return {
            "status": "success",
            "message": "Logged out successfully."
        }

    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }

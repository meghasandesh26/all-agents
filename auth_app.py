
import streamlit as st

from utils.authentication import (
    register_farmer,
    login_farmer,
    logout_farmer,
    send_phone_change_otp,
    verify_phone_change_otp,
    send_phone_login_otp,
    verify_phone_login_otp
)

from utils.supabase_client import get_supabase_client
from utils.geocoding import get_coordinates

from utils.location_data import (
    get_states,
    get_districts,
    get_subdistricts,
    get_villages
)


# --------------------------------------------------
# PAGE CONFIGURATION
# --------------------------------------------------

st.set_page_config(
    page_title="AgriAgent - Farmer Portal",
    page_icon="🌱",
    layout="centered"
)

st.title("🌱 AgriAgent")
st.subheader("Agricultural Decision Support System")
st.write("Your intelligent agricultural assistant.")
st.divider()


# --------------------------------------------------
# CACHE LOCATION DATA
# --------------------------------------------------

@st.cache_data(ttl=86400, show_spinner=False)
def load_states():
    return get_states()


@st.cache_data(ttl=86400, show_spinner=False)
def load_districts(state_code):
    return get_districts(state_code)


@st.cache_data(ttl=86400, show_spinner=False)
def load_subdistricts(district_code):
    return get_subdistricts(district_code)


@st.cache_data(ttl=86400, show_spinner=False)
def load_villages(subdistrict_code):
    return get_villages(subdistrict_code)


# --------------------------------------------------
# LOCATION DROPDOWN RESET FUNCTIONS
# --------------------------------------------------

def reset_after_state():
    for key in [
        "location_district",
        "location_taluk",
        "location_village"
    ]:
        st.session_state.pop(key, None)


def reset_after_district():
    for key in [
        "location_taluk",
        "location_village"
    ]:
        st.session_state.pop(key, None)


def reset_after_taluk():
    st.session_state.pop("location_village", None)


# --------------------------------------------------
# FARMER PROFILE PAGE
# --------------------------------------------------

def farmer_profile_page():

    user = st.session_state["supabase_user"]
    supabase = get_supabase_client()

    st.success("Welcome to AgriAgent!")
    st.write("Logged in as:", user.email)

    st.divider()

    st.subheader("🌱 Farmer Profile")

    st.write(
        "Enter your personal and farm details "
        "to receive personalized recommendations."
    )

    # FETCH EXISTING PROFILE

    try:
        response = (
            supabase.table("farmer_profiles")
            .select("*")
            .eq("id", user.id)
            .limit(1)
            .execute()
        )

        profile = response.data[0] if response.data else {}

    except Exception as e:
        st.error(f"Unable to load profile: {e}")
        profile = {}

    if st.session_state.pop("coordinates_saved_message", False):
        st.success("Farm coordinates saved successfully!")

    # DROPDOWN OPTIONS

    languages = [
        "English",
        "Kannada",
        "Hindi",
        "Tamil",
        "Telugu",
        "Malayalam",
        "Other"
    ]

    soil_types = [
        "Select",
        "Red Soil",
        "Black Soil",
        "Alluvial Soil",
        "Clay Soil",
        "Sandy Soil",
        "Other"
    ]

    irrigation_methods = [
        "Select",
        "Rainfed",
        "Canal",
        "Drip Irrigation",
        "Sprinkler",
        "Borewell",
        "Other"
    ]

    land_units = [
        "Acres",
        "Hectares",
        "Guntas"
    ]

    language_index = (
        languages.index(profile["preferred_language"])
        if profile.get("preferred_language") in languages
        else 0
    )

    soil_index = (
        soil_types.index(profile["soil_type"])
        if profile.get("soil_type") in soil_types
        else 0
    )

    irrigation_index = (
        irrigation_methods.index(profile["irrigation_method"])
        if profile.get("irrigation_method") in irrigation_methods
        else 0
    )

    unit_index = (
        land_units.index(profile["land_area_unit"])
        if profile.get("land_area_unit") in land_units
        else 0
    )

    # --------------------------------------------------
    # FARM LOCATION - DYNAMIC DROPDOWNS
    # --------------------------------------------------

    st.markdown("#### 📍 Farm Location")

    st.caption(
        "Select your location step by step. "
        "Each dropdown updates according to your selection."
    )

    # STATE

    try:
        states = load_states()

        state_names = [
            item["name"] for item in states
        ]

        state_options = ["Select state"] + state_names

        saved_state = profile.get("state") or ""

        state_index = (
            state_options.index(saved_state)
            if saved_state in state_options
            else 0
        )

        selected_state = st.selectbox(
            "Select State",
            options=state_options,
            index=state_index,
            key="location_state",
            on_change=reset_after_state
        )

    except Exception as e:
        st.error(f"Unable to load states: {e}")
        selected_state = "Select state"
        states = []

    # DISTRICT

    selected_district = "Select district"
    districts = []

    if selected_state != "Select state":

        state_item = next(
            (
                item for item in states
                if item["name"] == selected_state
            ),
            None
        )

        if state_item:
            try:
                districts = load_districts(
                    state_item["code"]
                )

                district_names = [
                    item["name"] for item in districts
                ]

                district_options = (
                    ["Select district"] + district_names
                )

                saved_district = (
                    profile.get("district") or ""
                    if selected_state == profile.get("state")
                    else ""
                )

                district_index = (
                    district_options.index(saved_district)
                    if saved_district in district_options
                    else 0
                )

                selected_district = st.selectbox(
                    "Select District",
                    options=district_options,
                    index=district_index,
                    key="location_district",
                    on_change=reset_after_district
                )

            except Exception as e:
                st.error(f"Unable to load districts: {e}")

    # TALUK / SUB-DISTRICT

    selected_taluk = "Select taluk"
    subdistricts = []

    if selected_district != "Select district":

        district_item = next(
            (
                item for item in districts
                if item["name"] == selected_district
            ),
            None
        )

        if district_item:
            try:
                subdistricts = load_subdistricts(
                    district_item["code"]
                )

                taluk_names = [
                    item["name"] for item in subdistricts
                ]

                taluk_options = (
                    ["Select taluk"] + taluk_names
                )

                saved_taluk = (
                    profile.get("taluk") or ""
                    if (
                        selected_state == profile.get("state")
                        and selected_district == profile.get("district")
                    )
                    else ""
                )

                taluk_index = (
                    taluk_options.index(saved_taluk)
                    if saved_taluk in taluk_options
                    else 0
                )

                selected_taluk = st.selectbox(
                    "Select Taluk / Sub-district",
                    options=taluk_options,
                    index=taluk_index,
                    key="location_taluk",
                    on_change=reset_after_taluk
                )

            except Exception as e:
                st.error(f"Unable to load taluks: {e}")

    # VILLAGE

    selected_village = "Select village"
    villages = []

    if selected_taluk != "Select taluk":

        taluk_item = next(
            (
                item for item in subdistricts
                if item["name"] == selected_taluk
            ),
            None
        )

        if taluk_item:
            try:
                villages = load_villages(
                    taluk_item["code"]
                )

                village_names = [
                    item["name"] for item in villages
                ]

                village_options = (
                    ["Select village"] + village_names
                )

                saved_village = (
                    profile.get("village") or ""
                    if (
                        selected_state == profile.get("state")
                        and selected_district == profile.get("district")
                        and selected_taluk == profile.get("taluk")
                    )
                    else ""
                )

                village_index = (
                    village_options.index(saved_village)
                    if saved_village in village_options
                    else 0
                )

                selected_village = st.selectbox(
                    "Search and Select Village",
                    options=village_options,
                    index=village_index,
                    key="location_village"
                )

            except Exception as e:
                st.error(f"Unable to load villages: {e}")

    if selected_village != "Select village":
        st.success(
            f"Selected location: {selected_village}, "
            f"{selected_taluk}, {selected_district}, "
            f"{selected_state}"
        )

    # --------------------------------------------------
    # FARMER PROFILE FORM
    # --------------------------------------------------

    with st.form("farmer_profile_form"):

        st.markdown("#### Personal Information")

        full_name = st.text_input(
            "Full Name",
            value=profile.get("full_name") or ""
        )

        phone = st.text_input(
            "Mobile Number",
            value=profile.get("phone") or "",
            disabled=True,
            help="To change your mobile number, use the Phone Number Verification section below."
        )

        preferred_language = st.selectbox(
            "Preferred Language",
            languages,
            index=language_index
        )

        st.markdown("#### Farm Information")

        land_area = st.number_input(
            "Land Area",
            min_value=0.0,
            value=float(profile.get("land_area") or 0.0),
            step=0.5
        )

        land_area_unit = st.selectbox(
            "Land Area Unit",
            land_units,
            index=unit_index
        )

        main_crop = st.text_input(
            "Main Crop",
            value=profile.get("main_crop") or ""
        )

        soil_type = st.selectbox(
            "Soil Type",
            soil_types,
            index=soil_index
        )

        irrigation_method = st.selectbox(
            "Irrigation Method",
            irrigation_methods,
            index=irrigation_index
        )

        save_button = st.form_submit_button(
            "Save / Update Profile",
            use_container_width=True
        )

    # SAVE PROFILE

    if save_button:

        if not full_name.strip():
            st.warning("Please enter your name.")

        elif (
            selected_state == "Select state"
            or selected_district == "Select district"
            or selected_taluk == "Select taluk"
            or selected_village == "Select village"
        ):
            st.warning(
                "Please select your State, District, "
                "Taluk and Village."
            )

        else:

            location_changed = any([
                selected_state != (profile.get("state") or ""),
                selected_district != (profile.get("district") or ""),
                selected_taluk != (profile.get("taluk") or ""),
                selected_village != (profile.get("village") or "")
            ])

            profile_data = {
                "id": user.id,
                "full_name": full_name.strip(),
                # Phone number is changed only after OTP verification.
                "phone": profile.get("phone") or "",
                "preferred_language": preferred_language,
                "state": selected_state,
                "district": selected_district,
                "taluk": selected_taluk,
                "village": selected_village,
                "land_area": land_area,
                "land_area_unit": land_area_unit,
                "main_crop": main_crop.strip(),
                "soil_type": soil_type,
                "irrigation_method": irrigation_method
            }

            if location_changed:
                profile_data["farm_latitude"] = None
                profile_data["farm_longitude"] = None

            try:
                supabase.table("farmer_profiles").upsert(
                    profile_data
                ).execute()

                st.session_state.pop("location_results", None)
                st.session_state.pop("selected_location", None)

                st.success("Farmer profile saved successfully!")
                st.rerun()

            except Exception as e:
                st.error(f"Unable to save profile: {e}")

    # --------------------------------------------------
    # PHONE NUMBER VERIFICATION
    # --------------------------------------------------

    st.divider()
    st.subheader("📱 Phone Number Verification")

    current_phone = profile.get("phone") or ""
    if current_phone:
        st.write("Verified mobile number:", current_phone)
    else:
        st.info("No mobile number has been added to this account yet.")

    st.caption(
        "Enter your mobile number with country code. "
        "Example: +919876543210. The number is saved only after OTP verification."
    )

    with st.form("phone_change_request_form"):
        new_phone_number = st.text_input(
            "New Mobile Number",
            value="",
            placeholder="+919876543210",
            key="new_phone_number_input"
        )
        send_phone_otp_button = st.form_submit_button(
            "Send Verification OTP",
            use_container_width=True
        )

    if send_phone_otp_button:
        cleaned_phone = new_phone_number.strip()
        digits = "".join(char for char in cleaned_phone if char.isdigit())

        if not cleaned_phone:
            st.warning("Please enter your mobile number.")
        elif not cleaned_phone.startswith("+") or len(digits) < 10 or len(digits) > 15:
            st.warning(
                "Enter a valid number with country code, for example +919876543210."
            )
        elif cleaned_phone == current_phone:
            st.info("This mobile number is already saved in your profile.")
        else:
            try:
                with st.spinner("Sending verification OTP..."):
                    otp_result = send_phone_change_otp(cleaned_phone)

                if otp_result.get("status") == "success":
                    st.session_state["pending_phone_change"] = cleaned_phone
                    st.success(
                        otp_result.get(
                            "message",
                            "OTP request completed. Enter the verification code below."
                        )
                    )
                else:
                    st.error(
                        otp_result.get("message", "Unable to send OTP. Please try again.")
                    )
            except Exception as e:
                st.error(f"Unable to send verification OTP: {e}")

    pending_phone = st.session_state.get("pending_phone_change")

    if pending_phone:
        st.info(f"Enter the OTP sent for {pending_phone}.")

        with st.form("phone_change_verify_form"):
            phone_change_otp = st.text_input(
                "Enter OTP",
                max_chars=6,
                key="phone_change_otp_input"
            )
            verify_phone_button = st.form_submit_button(
                "Verify and Save Mobile Number",
                use_container_width=True
            )

        if verify_phone_button:
            if not phone_change_otp.strip():
                st.warning("Please enter the OTP.")
            else:
                try:
                    with st.spinner("Verifying mobile number..."):
                        verify_result = verify_phone_change_otp(
                            pending_phone,
                            phone_change_otp.strip()
                        )

                    if verify_result.get("status") == "success":
                        st.session_state.pop("pending_phone_change", None)
                        st.session_state.pop("phone_change_otp_input", None)
                        st.success(
                            verify_result.get(
                                "message",
                                "Mobile number verified and updated successfully."
                            )
                        )
                        st.rerun()
                    else:
                        st.error(
                            verify_result.get("message", "OTP verification failed. Please try again.")
                        )
                except Exception as e:
                    st.error(f"Unable to verify OTP: {e}")

    # --------------------------------------------------
    # FARM LOCATION COORDINATES
    # --------------------------------------------------

    st.divider()

    st.subheader("📍 Farm Location Coordinates")

    st.write(
        "Find the approximate latitude and longitude "
        "of your selected village."
    )

    if (
        profile.get("farm_latitude") is not None
        and profile.get("farm_longitude") is not None
    ):
        st.success("Village coordinates are already saved.")

        st.write("Latitude:", profile["farm_latitude"])
        st.write("Longitude:", profile["farm_longitude"])

    else:
        st.info("Village coordinates have not been saved yet.")

    st.caption(
        "Save your farmer profile before searching "
        "for coordinates."
    )

    if st.button(
        "Find Village Coordinates",
        use_container_width=True
    ):

        saved_village = profile.get("village") or ""
        saved_district = profile.get("district") or ""
        saved_state = profile.get("state") or ""
        saved_taluk = profile.get("taluk") or ""

        if (
            not saved_village
            or not saved_district
            or not saved_state
            or not saved_taluk
        ):
            st.warning(
                "Please save your complete farm location first."
            )

        else:
            with st.spinner("Finding village coordinates..."):

                result = get_coordinates(
                    village=saved_village,
                    district=saved_district,
                    state=saved_state,
                    taluk=saved_taluk
                )

            if result["status"] == "success":

                results = result["results"]

                if (
                    len(results) == 1
                    and results[0].get("coordinate_source")
                    == "Verified village centroid"
                ):

                    selected_place = results[0]

                    latitude = selected_place["latitude"]
                    longitude = selected_place["longitude"]

                    try:
                        supabase.table("farmer_profiles").update({
                            "farm_latitude": latitude,
                            "farm_longitude": longitude
                        }).eq("id", user.id).execute()

                        st.session_state.pop(
                            "location_results",
                            None
                        )

                        st.session_state.pop(
                            "selected_location",
                            None
                        )

                        st.session_state["coordinates_saved_message"] = True
                        st.rerun()

                    except Exception as e:
                        st.error(
                            f"Unable to save coordinates: {e}"
                        )

                else:
                    st.session_state["location_results"] = results

                    st.session_state.pop(
                        "selected_location",
                        None
                    )

                    st.info(
                        "Please check the matching locations "
                        "and confirm the correct one."
                    )

            elif result["status"] == "not_found":

                st.session_state.pop(
                    "location_results",
                    None
                )

                st.warning(
                    result.get(
                        "message",
                        "Location not found."
                    )
                )

            else:
                st.error(result["message"])

    # DISPLAY OTHER MATCHING LOCATIONS

    if st.session_state.get("location_results"):

        location_results = st.session_state["location_results"]

        selected_place = st.selectbox(
            "Select the matching location",
            options=location_results,
            format_func=lambda place: (
                f'{place.get("name", "")}, '
                f'{place.get("admin2", "")}, '
                f'{place.get("admin1", "")}'
            ),
            key="selected_location"
        )

        latitude = selected_place["latitude"]
        longitude = selected_place["longitude"]

        st.markdown("#### Location Details")

        st.write("Place:", selected_place.get("name"))
        st.write("Latitude:", latitude)
        st.write("Longitude:", longitude)

        st.caption(
            "These coordinates represent an approximate "
            "village location, not your exact farm boundary."
        )

        if st.button(
            "Confirm and Save Coordinates",
            use_container_width=True
        ):

            try:
                supabase.table("farmer_profiles").update({
                    "farm_latitude": latitude,
                    "farm_longitude": longitude
                }).eq("id", user.id).execute()

                st.session_state.pop(
                    "location_results",
                    None
                )

                st.session_state.pop(
                    "selected_location",
                    None
                )

                st.session_state["coordinates_saved_message"] = True
                st.rerun()

            except Exception as e:
                st.error(
                    f"Unable to save coordinates: {e}"
                )

    # --------------------------------------------------
    # LOGOUT
    # --------------------------------------------------

    st.divider()

    if st.button("Logout", use_container_width=True):

        result = logout_farmer()

        if result["status"] == "success":

            st.session_state.pop("location_results", None)
            st.session_state.pop("selected_location", None)
            st.session_state.pop("coordinates_saved_message", None)

            st.success(result["message"])
            st.rerun()

        else:
            st.error(result["message"])


# --------------------------------------------------
# MAIN APPLICATION
# --------------------------------------------------

if "supabase_user" in st.session_state:

    farmer_profile_page()

else:

    tab1, tab2 = st.tabs([
        "Farmer Login",
        "New Farmer Registration"
    ])

    # --------------------------------------------------
    # FARMER LOGIN - EMAIL AND PHONE
    # --------------------------------------------------

    with tab1:

        st.subheader("Existing Farmer Login")

        login_method = st.radio(
            "Choose Login Method",
            ["Email Login", "Phone Login"],
            horizontal=True,
            key="login_method"
        )

        # EMAIL LOGIN - SUPABASE AUTHENTICATION

        if login_method == "Email Login":

            with st.form("login_form"):

                email = st.text_input(
                    "Email Address",
                    key="login_email"
                )

                password = st.text_input(
                    "Password",
                    type="password",
                    key="login_password"
                )

                login_button = st.form_submit_button(
                    "Login",
                    use_container_width=True
                )

            if login_button:

                if not email.strip() or not password:
                    st.warning(
                        "Please enter both email and password."
                    )

                else:
                    with st.spinner("Logging in..."):

                        result = login_farmer(
                            email.strip(),
                            password
                        )

                    if result["status"] == "success":
                        st.success(result["message"])
                        st.rerun()

                    else:
                        st.error(result["message"])

        
        # PHONE LOGIN - SUPABASE OTP AUTHENTICATION

        else:

            st.write("Login using your verified mobile number.")

            phone_number = st.text_input(
                "Verified Mobile Number",
                placeholder="+919876543210",
                key="demo_phone_number"
            )

            # SEND LOGIN OTP

            if st.button(
                "Send OTP",
                use_container_width=True,
                key="send_demo_otp"
            ):

                if not phone_number.strip():
                    st.warning("Please enter your mobile number.")

                else:
                    with st.spinner("Requesting login OTP..."):

                        result = send_phone_login_otp(
                            phone_number.strip()
                        )

                    if result["status"] == "success":
                        st.success(result["message"])
                        st.rerun()

                    else:
                        st.error(result["message"])

            # OTP VERIFICATION

            pending_phone = st.session_state.get(
                "pending_phone_login"
            )

            if pending_phone:

                st.info(
                    f"Enter the OTP for {pending_phone}."
                )

                if phone_number.strip() != pending_phone:
                    st.warning(
                        "The mobile number has changed. "
                        "Please enter the number for which OTP was requested."
                    )

                else:

                    with st.form("phone_otp_form"):

                        otp_input = st.text_input(
                            "Enter OTP",
                            max_chars=6,
                            key="demo_otp_input"
                        )

                        verify_button = st.form_submit_button(
                            "Verify OTP and Login",
                            use_container_width=True
                        )

                    if verify_button:

                        if not otp_input.strip():
                            st.warning("Please enter the OTP.")

                        else:
                            with st.spinner("Verifying OTP..."):

                                result = verify_phone_login_otp(
                                    pending_phone,
                                    otp_input.strip()
                                )

                            if result["status"] == "success":

                                st.success(result["message"])
                                st.rerun()

                            else:
                                st.error(result["message"])


    # --------------------------------------------------
    # NEW FARMER REGISTRATION
    # --------------------------------------------------

    with tab2:

        st.subheader("New Farmer Registration")

        with st.form("registration_form"):

            full_name = st.text_input(
                "Full Name",
                key="register_name"
            )

            reg_email = st.text_input(
                "Email Address",
                key="register_email"
            )

            phone = st.text_input(
                "Mobile Number (with country code)",
                placeholder="+919876543210",
                key="register_phone"
            )

            reg_password = st.text_input(
                "Create Password",
                type="password",
                key="register_password"
            )

            confirm_password = st.text_input(
                "Confirm Password",
                type="password",
                key="confirm_password"
            )

            register_button = st.form_submit_button(
                "Register",
                use_container_width=True
            )

        if register_button:

            missing_fields = []

            if not full_name.strip():
                missing_fields.append("Full Name")

            if not reg_email.strip():
                missing_fields.append("Email Address")

            if not phone.strip():
                missing_fields.append("Mobile Number")

            if not reg_password:
                missing_fields.append("Create Password")

            if not confirm_password:
                missing_fields.append("Confirm Password")

            if missing_fields:

                st.warning(
                    "Please fill in: " + ", ".join(missing_fields)
                )

            elif (
                "@" not in reg_email
                or "." not in reg_email.split("@")[-1]
            ):

                st.error("Please enter a valid email address.")

            elif len(reg_password) < 8:

                st.error(
                    "Password must contain at least 8 characters."
                )

            elif reg_password != confirm_password:

                st.error("Passwords do not match.")

            else:

                with st.spinner("Registering farmer..."):

                    result = register_farmer(
                        full_name.strip(),
                        reg_email.strip(),
                        reg_password,
                        phone.strip()
                    )

                if result["status"] == "success":
                    st.success(result["message"])

                else:
                    st.error(result["message"])

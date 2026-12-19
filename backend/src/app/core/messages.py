from enum import Enum


class ValidationMessage(str, Enum):
    PASSWORD_NO_WHITESPACE = "Mật khẩu không được chứa khoảng trắng"
    PASSWORD_NO_UPPERCASE = "Mật khẩu phải chứa ít nhất một chữ cái viết hoa"
    PASSWORD_NO_LOWERCASE = "Mật khẩu phải chứa ít nhất một chữ cái viết thường"
    PASSWORD_NO_DIGIT = "Mật khẩu phải chứa ít nhất một chữ số"
    PASSWORD_NO_SPECIAL_CHARACTER = "Mật khẩu phải chứa ít nhất một ký tự đặc biệt"

    USERNAME_NO_WHITESPACE = "Tên đăng nhập không được chứa khoảng trắng"
    USERNAME_NO_SPECIAL_CHARACTER = "Tên đăng nhập không được chứa ký tự đặc biệt"

    DISPLAY_NAME_NO_LINE_BREAKS = (
        "Tên hiển thị không được chứa ký tự tab hoặc xuống dòng"
    )
    DISPLAY_NAME_NO_DIGIT = "Tên hiển thị không được chứa chữ số"
    DISPLAY_NAME_NO_SPECIAL_CHARACTER = "Tên hiển thị không được chứa ký tự đặc biệt"

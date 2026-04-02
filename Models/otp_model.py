from pydantic import BaseModel


class OtpSendRequest(BaseModel):
    order_id: int
    phone:    str       # 10-digit Indian mobile number


class OtpVerifyRequest(BaseModel):
    order_id: int
    otp:      str       # 6-digit code


class OtpSendResponse(BaseModel):
    success:             bool
    message:             str
    sent_to:             str    # masked phone e.g. +91 98XXXXX210
    resend_after_secs:   int    # seconds until resend is allowed
    expires_in_secs:     int    # seconds until OTP expires


class OtpStatusResponse(BaseModel):
    sent_to:                    str
    expires_in_secs:            int
    resend_in_secs:             int
    verify_attempts_remaining:  int
    send_attempts_remaining:    int
    verified:                   bool

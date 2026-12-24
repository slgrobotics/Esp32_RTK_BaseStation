#include <time.h>

WiFiClientSecure sslClient;
SMTPClient smtp(sslClient);

#define emailSubject          "ESP32 RTK GPS Station Report"

void smtpStatusCallback(SMTPStatus status)
{
  if (status.text.length() > 0)
    Trace(status.text);
}

bool syncEmailClock()
{
  if (time(nullptr) < 1700000000)
  {
    configTime(0, 0, "pool.ntp.org");
    const unsigned long startedAt = millis();
    while (time(nullptr) < 1700000000 && millis() - startedAt < 15000)
      delay(250);
  }

  return time(nullptr) >= 1700000000;
}

void sendEmail()
{
  if (!isWifiConnected())
  {
    Error("Cannot send email: WiFi is not connected");
    return;
  }

  if (!syncEmailClock())
  {
    Error("Cannot send email: system time did not synchronize");
    return;
  }

  sslClient.setInsecure();
  if (!smtp.connect(smtpServer, smtpServerPort, smtpStatusCallback) || !smtp.isConnected())
  {
    Error("ReadyMail could not connect to the SMTP server");
    smtp.stop();
    return;
  }

  if (!smtp.authenticate(emailSenderAccount, emailSenderPassword, readymail_auth_password))
  {
    Error("ReadyMail SMTP authentication failed");
    smtp.stop();
    return;
  }

  SMTPMessage message;
  message.headers.add(rfc822_from, "ESP32 <" + String(emailSenderAccount) + ">");
  message.headers.add(rfc822_to, emailRecipient);
  message.headers.add(rfc822_subject, emailSubject);
  message.headers.addCustom("Importance", "Normal");
  message.text.body("Your RTK Base Station - Sent from ESP32 board");
  message.html.body("<div style=\"color:#2f4468;\"><h2>Your RTK Base Station</h2><p>- Sent from ESP32 board</p></div>");
  message.timestamp = time(nullptr);

  if (!smtp.send(message))
    Error("ReadyMail failed to send the email");
  else
    Trace("Email sent successfully");

  if (smtp.isConnected() && !smtp.logout())
    Error("ReadyMail failed to close the SMTP session cleanly");
  smtp.stop();
}

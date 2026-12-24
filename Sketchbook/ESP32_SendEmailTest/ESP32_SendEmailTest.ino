
// https://randomnerdtutorials.com/esp32-send-email-smtp-server-arduino-ide/

/*
  Rui Santos
  Complete project details at https://RandomNerdTutorials.com/esp32-send-email-smtp-server-arduino-ide/

  Permission is hereby granted, free of charge, to any person obtaining a copy
  of this software and associated documentation files.

  The above copyright notice and this permission notice shall be included in all
  copies or substantial portions of the Software.
*/

// Send one test message per boot using ReadyMail and implicit TLS.
#include <WiFi.h>
#include <WiFiClientSecure.h>
#define ENABLE_SMTP
#include <ReadyMail.h>
#include "secrets.h"
#include <time.h>

WiFiClientSecure sslClient;
SMTPClient smtp(sslClient);

#define emailSubject          "ESP32 Email Test"

void smtpStatusCallback(SMTPStatus status)
{
  if (status.text.length() > 0)
    Serial.println(status.text);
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
  if (WiFi.status() != WL_CONNECTED)
  {
    Serial.println("Cannot send email: WiFi is not connected");
    return;
  }

  if (!syncEmailClock())
  {
    Serial.println("Cannot send email: system time did not synchronize");
    return;
  }

  // Match the station test setup. This skips server certificate verification.
  sslClient.setInsecure();
  if (!smtp.connect(smtpServer, smtpServerPort, smtpStatusCallback) || !smtp.isConnected())
  {
    Serial.println("ReadyMail could not connect to the SMTP server");
    smtp.stop();
    return;
  }

  if (!smtp.authenticate(emailSenderAccount, emailSenderPassword, readymail_auth_password))
  {
    Serial.println("ReadyMail SMTP authentication failed");
    smtp.stop();
    return;
  }

  SMTPMessage message;
  message.headers.add(rfc822_from, "ESP32 <" + String(emailSenderAccount) + ">");
  message.headers.add(rfc822_to, emailRecipient);
  message.headers.add(rfc822_subject, emailSubject);
  message.headers.addCustom("Importance", "High");
  message.text.body("Hello World! - Sent from ESP32 board");
  message.html.body("<div style=\"color:#2f4468;\"><h1>Hello World!</h1><p>- Sent from ESP32 board</p></div>");
  message.timestamp = time(nullptr);

  if (!smtp.send(message))
    Serial.println("ReadyMail failed to send the email");
  else
    Serial.println("Email sent successfully");

  if (smtp.isConnected() && !smtp.logout())
    Serial.println("ReadyMail failed to close the SMTP session cleanly");
  smtp.stop();
}

void setup()
{
  Serial.begin(115200);
  Serial.println("Connecting to WiFi");
  WiFi.mode(WIFI_STA);
  WiFi.begin(ssid, password);
  const unsigned long startedAt = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - startedAt < 30000)
    delay(250);

  sendEmail();
}

void loop()
{
  delay(1000);
}

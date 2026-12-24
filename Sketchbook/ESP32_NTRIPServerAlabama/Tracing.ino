
void Trace(String str)
{
  printPrefix();
  Serial.println(str);
}

void Error(String str)
{
  lastErrorMs = uptimeMs();
  str.toCharArray(stationError, sizeof(stationError));
  printPrefix();
  Serial.print("Error: ");
  Serial.println(str);
}

void printPrefix()
{
  Serial.print("s: ");
  Serial.print(((double)millis())/1000.0, 3);
  Serial.print(" | ");
}

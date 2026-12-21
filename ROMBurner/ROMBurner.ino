/*
  ROMBurner.ino - Arduino Uno R3 firmware for the ROMBurner PCB
  (AT28C64B / AT28C256 parallel EEPROM programmer)

  Pin map, taken from hardware/romburner/ROMBurner.kicad_sch:

    Uno pin  AVR port  Net
    -------  --------  ------------------------------------------------
    D8       PB0       74HCT595 chain SER   (U1 pin 14)
    D9       PB1       74HCT595 SRCLK       (U1 + U2 pin 11)
    D5       PD5       74HCT595 RCLK        (U1 + U2 pin 12)
    D10      PB2       EEPROM /WE  (also WRITE LED, lit when low)
    D11      PB3       EEPROM /OE  (also READ LED,  lit when low)
    D12      PB4       EEPROM /CE
    A0..A5   PC0..PC5  EEPROM I/O0..I/O5
    D6, D7   PD6, PD7  EEPROM I/O6, I/O7
    D0-D4, D13         not connected

  Address chain: U1 QA..QH = A0..A7, U2 QA..QG = A8..A14 (U2 QH unused),
  U1 QH' feeds U2 SER.  Shifting a 16-bit word MSB first therefore puts
  bit n of the word on address line An.  Both '595 /OE pins are grounded,
  so the address bus is always driven and the data bus is the only thing
  we turn around.

  Data byte = (PIND & 0xC0) | (PINC & 0x3F), which is why the data pins
  ended up on A0..A5 + D6/D7.

  Writes use the AT28C64B page mode (up to 64 bytes per page, all bytes
  inside one 64-byte page; AT28C256 is the same).  The AT28C64B has no
  RDY/BUSY pin (pin 1 is A14 on this board), so end-of-write is detected
  with DATA polling on I/O7.  Software data protection is assumed off
  (factory default); if a chip had SDP enabled the verify step will fail.

  Serial protocol, 115200 8N1.  Replies are text lines ("OK" or
  "E:<reason>"), terminated by CR LF.

    'I'                           -> "ROMBURN 1"
    'R' addr16 len16              -> "OK" then len raw bytes
    'W' addr16 n8 <n data bytes>  -> "OK" or "E:..."   (1 <= n <= 64,
                                      must not cross a 64-byte page)
    all 16-bit values little endian

  Each write command programs the page, waits for DATA polling to
  finish, then reads the bytes back and compares them.
*/

#include <Arduino.h>

#define FW_ID "ROMBURN 1"

#define SER_BIT    _BV(PB0)
#define SRCLK_BIT  _BV(PB1)
#define WE_BIT     _BV(PB2)
#define OE_BIT     _BV(PB3)
#define CE_BIT     _BV(PB4)
#define RCLK_BIT   _BV(PD5)

#define DATA_C_MASK 0x3F   // I/O0..I/O5 on PC0..PC5
#define DATA_D_MASK 0xC0   // I/O6, I/O7 on PD6, PD7

#define PAGE_SIZE     64
#define ADDR_SPACE    0x8000UL   // 15 address lines (AT28C256); C64B uses 13
#define POLL_TRIES    600        // x ~51 us = ~30 ms, tWC max is 10 ms

#ifndef NOP
#define NOP() __asm__ __volatile__("nop")
#endif
// ~310 ns at 16 MHz, covers tACC (150 ns) plus the '595 output delay
#define SETTLE() do { NOP(); NOP(); NOP(); NOP(); NOP(); } while (0)

#define CE_LOW()   (PORTB &= ~CE_BIT)
#define CE_HIGH()  (PORTB |= CE_BIT)
#define OE_LOW()   (PORTB &= ~OE_BIT)
#define OE_HIGH()  (PORTB |= OE_BIT)
#define WE_LOW()   (PORTB &= ~WE_BIT)
#define WE_HIGH()  (PORTB |= WE_BIT)

static uint8_t pageBuf[PAGE_SIZE];

static inline void dataInput() {
  DDRC &= ~DATA_C_MASK;
  DDRD &= ~DATA_D_MASK;
  PORTC &= ~DATA_C_MASK;            // no pull-ups
  PORTD &= ~DATA_D_MASK;
}

static inline void dataDrive(uint8_t v) {
  PORTC = (PORTC & ~DATA_C_MASK) | (v & DATA_C_MASK);
  PORTD = (PORTD & ~DATA_D_MASK) | (v & DATA_D_MASK);
  DDRC |= DATA_C_MASK;
  DDRD |= DATA_D_MASK;
}

static inline uint8_t dataRead() {
  return (PINC & DATA_C_MASK) | (PIND & DATA_D_MASK);
}

// Shift a 16-bit address out MSB first, then latch it onto the outputs.
static void setAddress(uint16_t a) {
  for (uint8_t i = 0; i < 16; i++) {
    if (a & 0x8000) PORTB |= SER_BIT; else PORTB &= ~SER_BIT;
    PORTB |= SRCLK_BIT;
    PORTB &= ~SRCLK_BIT;
    a <<= 1;
  }
  PORTD |= RCLK_BIT;
  PORTD &= ~RCLK_BIT;
}

static void replyErr(const __FlashStringHelper *s) {
  Serial.print(F("E:"));
  Serial.println(s);
}

// Throw away whatever the host is still sending after an error.
static void drain() {
  delay(50);
  while (Serial.available()) Serial.read();
}

static void cmdRead() {
  uint8_t h[4];
  if (Serial.readBytes(h, 4) != 4) { replyErr(F("TIMEOUT")); return; }
  uint16_t addr = h[0] | ((uint16_t)h[1] << 8);
  uint16_t len  = h[2] | ((uint16_t)h[3] << 8);
  if (len == 0) { replyErr(F("LEN")); return; }
  if ((uint32_t)addr + len > ADDR_SPACE) { replyErr(F("RANGE")); return; }

  Serial.println(F("OK"));
  uint8_t buf[64];
  CE_LOW();
  OE_LOW();
  while (len) {
    uint8_t n = len > sizeof(buf) ? sizeof(buf) : (uint8_t)len;
    for (uint8_t i = 0; i < n; i++) {
      setAddress(addr++);
      SETTLE();
      buf[i] = dataRead();
    }
    Serial.write(buf, n);
    len -= n;
  }
  OE_HIGH();
  CE_HIGH();
}

static void cmdWrite() {
  uint8_t h[3];
  if (Serial.readBytes(h, 3) != 3) { replyErr(F("TIMEOUT")); return; }
  uint16_t addr = h[0] | ((uint16_t)h[1] << 8);
  uint8_t n = h[2];
  if (n == 0 || n > PAGE_SIZE)            { drain(); replyErr(F("LEN"));   return; }
  if ((uint32_t)addr + n > ADDR_SPACE)    { drain(); replyErr(F("RANGE")); return; }
  if ((addr >> 6) != ((addr + n - 1) >> 6)) { drain(); replyErr(F("PAGE")); return; }
  if (Serial.readBytes(pageBuf, n) != n)  { drain(); replyErr(F("TIMEOUT")); return; }

  // Load the page: one WE pulse per byte, each well inside tBLC (150 us).
  OE_HIGH();
  CE_LOW();
  for (uint8_t i = 0; i < n; i++) {
    setAddress(addr + i);
    dataDrive(pageBuf[i]);
    WE_LOW();
    NOP(); NOP(); NOP();              // tWP min is 100 ns
    WE_HIGH();
  }
  CE_HIGH();
  dataInput();

  // The chip starts its internal write 150 us after the last byte load.
  // Wait that out before polling, otherwise an early poll could read
  // the old data, look "done", and let the next page merge into this one.
  delayMicroseconds(250);

  // DATA polling: while busy, I/O7 reads back the complement of the
  // last byte written.  The address bus still holds the last address.
  const uint8_t last = pageBuf[n - 1];
  bool done = false;
  for (uint16_t t = 0; t < POLL_TRIES; t++) {
    CE_LOW();
    OE_LOW();
    SETTLE();
    uint8_t v = dataRead();
    OE_HIGH();
    CE_HIGH();
    if ((v & 0x80) == (last & 0x80)) { done = true; break; }
    delayMicroseconds(50);
  }
  if (!done) { replyErr(F("POLL")); return; }

  // Read back and compare.
  CE_LOW();
  OE_LOW();
  for (uint8_t i = 0; i < n; i++) {
    setAddress(addr + i);
    SETTLE();
    uint8_t got = dataRead();
    if (got != pageBuf[i]) {
      OE_HIGH();
      CE_HIGH();
      Serial.print(F("E:VERIFY "));
      Serial.print(addr + i, HEX);
      Serial.print(' ');
      Serial.print(got, HEX);
      Serial.print('/');
      Serial.println(pageBuf[i], HEX);
      return;
    }
  }
  OE_HIGH();
  CE_HIGH();
  Serial.println(F("OK"));
}

void setup() {
  // Control lines idle high (chip deselected, LEDs off).
  PORTB |= CE_BIT | OE_BIT | WE_BIT;
  PORTB &= ~(SER_BIT | SRCLK_BIT);
  DDRB  |= CE_BIT | OE_BIT | WE_BIT | SER_BIT | SRCLK_BIT;
  PORTD &= ~RCLK_BIT;
  DDRD  |= RCLK_BIT;
  dataInput();
  setAddress(0);

  Serial.begin(115200);
  Serial.setTimeout(500);
}

void loop() {
  if (!Serial.available()) return;
  int c = Serial.read();
  switch (c) {
    case 'I': Serial.println(F(FW_ID)); break;
    case 'R': cmdRead(); break;
    case 'W': cmdWrite(); break;
    case '\r': case '\n': case ' ': break;
    default: replyErr(F("CMD")); break;
  }
}

/* The stop box: a small chip with two relays between the battery and the motors of a machine.

   It keeps the motors on only while the stop service of the AI Brain answers its questions correctly, about 50 times a
   second. A STOP, a dead computer, a pulled cable, a wrong answer, a red button or a mistake in this program: each of them
   ends the answers or the program, and then the relays open. After that the motors stay off until a person presses the green
   button here AND the stop service says that everything may run (which takes two keys).

   For Arduino Uno and Nano (ATmega328P, 16 MHz, 5 V). Open it in the Arduino IDE and press Upload. No library is needed.
   Wiring, parts and the first test: docs/MACHINES.md. Tested only on a simulated chip so far. This is not a certified
   safety device: do not use it where a failure could hurt somebody.

   Lines from the box:  ?<16 hex>  a question        #hello, #test, #on, #off, #stuck, #fault, #not, #key  what happened
   Lines to the box:    =<16 hex>  the answer        !  off at once        K<64 hex>  a new key (hold the green button while
   the box starts)
*/
#include <avr/eeprom.h>
#include <avr/interrupt.h>
#include <avr/io.h>
#include <avr/pgmspace.h>
#include <avr/sleep.h>
#include <avr/wdt.h>
#include <stdint.h>
#include <string.h>
#include <util/atomic.h>

#define F_CLOCK 16000000UL
#define BAUD_RATE 115200UL
#define EVERY 20              /* ms between two questions */
#define WINDOW 85             /* ms from a question until the motors go off, unless it was answered correctly. The answer to the
                                 next question has to be there before that, so the way there and back may take 65 ms */
#define RELAY_ON 0            /* 0: the relay closes when the pin is low (most relay boards). 1: when it is high */
#define LIVE 200              /* reading of a sense pin (0 to 1023) from which on there is power: 1 V at the pin, 3 V at the battery */

/* pins: 2 green button, 3 red button, 4 relay 1, 5 relay 2, 6 hold-to-run button, 13 light, A0 between the relays, A1 motor side */
#define GREEN (PIND & _BV(PD2))         /* 0 while pressed */
#define LOOP_OPEN (PIND & (_BV(PD3) | _BV(PD6)))        /* 0 while the red button is out and the hold button is held */
#define K1 PD4
#define K2 PD5

enum { OFF, TEST, ON, FAULT };
static volatile uint8_t state = OFF;
static volatile uint8_t left;                   /* ms that the motors may stay on. Counts down in the interrupt */
static volatile uint16_t ms;
static volatile uint8_t opened;                 /* why the interrupt switched off: 1 silence, 2 a button */
static uint8_t key[32], have_key;
static uint32_t boot, asked;                    /* number of this start, number of this question */
static uint8_t question[8], want[8];            /* a question, and the right answer to it */
static uint8_t made;                            /* the next question is ready to be sent */
static uint8_t open_question;                   /* a question is out and not answered yet */
static uint16_t asked_at;

/* ------------------------------------------------------------------ relays */
/* always in one instruction (sbi, cbi), so that the interrupt can never come in the middle */
static inline void relay(uint8_t pin, uint8_t on) __attribute__((always_inline));
static inline void relay(uint8_t pin, uint8_t on) {
  if (on == RELAY_ON) PORTD |= _BV(pin); else PORTD &= ~_BV(pin);
}
static inline void both_off(void) {             /* the only way to the safe side; also called from the interrupt */
  relay(K1, 0);
  relay(K2, 0);
}

/* every millisecond, whatever the rest of the program does */
ISR(TIMER2_COMPA_vect) {
  static uint8_t loop_ms;
  ms++;
  loop_ms = LOOP_OPEN ? loop_ms + 1 : 0;        /* 2 ms, so that a spark is not taken for a button */
  if (loop_ms > 1) {
    both_off();
    if (state == ON || state == TEST) opened = 2;
    loop_ms = 2;
  }
  if (left) left--;
  if (!left) {                                  /* not only when the time runs out, but in every millisecond after that: whatever the
                                                   rest of the program is doing, without a fresh answer no relay stays closed */
    both_off();
    if ((state == ON || state == TEST) && !opened) opened = 1;
  }
}

/* ------------------------------------------------------------------ serial line, never waits */
static volatile uint8_t in[80], in_n, line_ready;
static uint8_t out[64];
static volatile uint8_t out_a, out_b;

ISR(USART_RX_vect) {
  uint8_t bad = UCSR0A & (_BV(FE0) | _BV(DOR0)), c = UDR0;
  if (line_ready) return;                       /* the last line has not been read yet */
  if (c == '\n') { line_ready = 1; return; }
  if (bad || in_n >= sizeof in) { in[0] = 'X'; if (!in_n) in_n = 1; return; }      /* not a line that we know */
  in[in_n++] = c;
}
ISR(USART_UDRE_vect) {
  if (out_a == out_b) { UCSR0B &= ~_BV(UDRIE0); return; }
  UDR0 = out[out_a];
  out_a = (out_a + 1) % sizeof out;
}
static void put(char c) {
  uint8_t next = (out_b + 1) % sizeof out;
  if (next == out_a) return;                    /* full: a lost letter does no harm */
  out[out_b] = c;
  out_b = next;
  UCSR0B |= _BV(UDRIE0);
}
static void say(const char *p) { for (char c; (c = pgm_read_byte(p)); p++) put(c); }
#define SAY(s) say(PSTR(s))
static void hex(const uint8_t *b, uint8_t n) {
  for (uint8_t i = 0; i < 2 * n; i++) {
    uint8_t v = i & 1 ? b[i / 2] & 15 : b[i / 2] >> 4;
    put(v < 10 ? '0' + v : 'a' + v - 10);
  }
}
static void number(uint32_t v) {
  char d[10];
  uint8_t n = 0;
  do d[n++] = '0' + v % 10; while (v /= 10);
  while (n) put(d[--n]);
}
static int8_t nibble(uint8_t c) { return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1; }
static uint8_t unhex(const volatile uint8_t *s, uint8_t *to, uint8_t n) {
  for (uint8_t i = 0; i < n; i++) {
    int8_t a = nibble(s[2 * i]), b = nibble(s[2 * i + 1]);
    if (a < 0 || b < 0) return 0;
    to[i] = a << 4 | b;
  }
  return 1;
}

/* ------------------------------------------------------------------ SHA-256 and HMAC (FIPS 180-4, FIPS 198-1) */
static const uint32_t KT[64] PROGMEM = {
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be,
  0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa,
  0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85,
  0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3,
  0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f,
  0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};
static const uint32_t H0[8] PROGMEM = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};

/* turning by whole bytes is cheap on this chip, by single bits it is not */
static inline uint32_t r1(uint32_t x) { return x >> 1 | x << 31; }
static inline uint32_t l1(uint32_t x) { return x << 1 | x >> 31; }
static inline uint32_t r8(uint32_t x) { return x >> 8 | x << 24; }
static inline uint32_t r16(uint32_t x) { return x >> 16 | x << 16; }

static void block(uint32_t h[8], const uint8_t p[64]) {
  uint32_t w[16], v[8];
  for (uint8_t i = 0; i < 16; i++) w[i] = (uint32_t)p[4 * i] << 24 | (uint32_t)p[4 * i + 1] << 16 | (uint16_t)p[4 * i + 2] << 8 | p[4 * i + 3];
  memcpy(v, h, 32);
#define V(k) v[(uint8_t)(k - i) & 7]
  for (uint8_t i = 0; i < 64; i++) {
    uint32_t *x = &w[i & 15];
    if (i >= 16) {
      uint32_t a = w[(i + 1) & 15], b = w[(i + 14) & 15], c = r16(a), d = r1(r16(b));
      *x += (l1(r8(a)) ^ r1(r1(c)) ^ a >> 3) + w[(i + 9) & 15] + (d ^ r1(r1(d)) ^ b >> 10);      /* 7 18 >>3, 17 19 >>10 */
    }
    uint32_t e = V(4), a = V(0), s;
    s = e ^ l1(l1(r16(e)));                     /* 14 */
    s = e ^ l1(l1(l1(r8(s))));                  /* 5 */
    s = l1(l1(r8(s)));                          /* 6: together 6, 11 and 25 */
    uint32_t t = V(7) + s + ((e & V(5)) ^ (~e & V(6))) + pgm_read_dword(&KT[i]) + *x;
    s = a ^ r1(r8(a));                          /* 9 */
    s = a ^ r1(r1(r1(r8(s))));                  /* 11 */
    s = r1(r1(s));                              /* 2: together 2, 13 and 22 */
    V(3) += t;
    V(7) = t + s + ((a & V(1)) ^ (a & V(2)) ^ (V(1) & V(2)));
  }
#undef V
  for (uint8_t i = 0; i < 8; i++) h[i] += v[i];
}

/* HMAC-SHA256: the first block of each half depends on the key alone, so it is done once, at the start */
static uint32_t half[2][8];
static void prepare(void) {
  uint8_t b[64];
  for (uint8_t r = 0; r < 2; r++) {
    memset(b, r ? 0x5c : 0x36, 64);
    for (uint8_t i = 0; i < 32; i++) b[i] ^= key[i];
    memcpy_P(half[r], H0, 32);
    block(half[r], b);
    wdt_reset();
  }
}
/* the first 8 bytes of HMAC-SHA256(key, m); m is at most 32 bytes long */
static void mac(const uint8_t *m, uint8_t n, uint8_t to[8]) {
  uint32_t h[8];
  uint8_t b[64], inner[32];
  for (uint8_t r = 0; r < 2; r++) {
    uint8_t len = r ? 32 : n;
    memcpy(h, half[r], 32);
    memset(b, 0, 64);
    memcpy(b, r ? inner : m, len);
    b[len] = 0x80;
    uint16_t bits = 8 * (64 + len);
    b[62] = bits >> 8;
    b[63] = bits;
    block(h, b);
    for (uint8_t i = 0; i < 32; i++) inner[i] = h[i / 4] >> (24 - 8 * (i & 3));
  }
  memcpy(to, inner, 8);
}

/* ------------------------------------------------------------------ small helpers */
static uint16_t now(void) { uint16_t t; ATOMIC_BLOCK(ATOMIC_RESTORESTATE) t = ms; return t; }
static uint16_t since(uint16_t t) { return now() - t; }

static uint8_t live(uint8_t channel) {          /* is there power at this place? */
  ADMUX = _BV(REFS0) | channel;
  ADCSRA |= _BV(ADSC);
  while (ADCSRA & _BV(ADSC)) {}
  return ADC > LIVE;
}

static void make(void) {                        /* takes 13 ms, so it is done while there is nothing else to do */
  uint8_t m[9];
  m[0] = 'q';
  memcpy(m + 1, &boot, 4);
  asked++;
  memcpy(m + 5, &asked, 4);
  mac(m, 9, question);                          /* nobody without the key can guess the next question */
  m[0] = 'a';
  memcpy(m + 1, question, 8);
  mac(m, 9, want);
  made = 1;
}

static void ask(void) {
  if (!made) make();
  put('?');
  hex(question, 8);
  put('\n');
  asked_at = now();
  made = 0;
  open_question = 1;
}

static void fault(uint8_t n);
static void off(uint8_t why, uint8_t new_state) {
  both_off();
  uint16_t t = now();
  while (live(0) && since(t) < 30) wdt_reset();         /* how long does relay 1 take to open? */
  uint16_t took = since(t);
  uint8_t sticks = live(0);
  ATOMIC_BLOCK(ATOMIC_RESTORESTATE) { left = 0; opened = 0; state = new_state; }
  if (sticks) SAY("#stuck "); else SAY("#off ");        /* "off" is only said when it is sure */
  switch (why) {
    case 1: SAY("silence "); break;
    case 2: SAY("button "); break;
    case 3: SAY("asked "); break;
    default: SAY("test "); break;
  }
  number(took);
  put('\n');
  if (!sticks) return;
  state = FAULT;                                        /* still power behind relay 1. Which one sticks? The motor side needs a moment to empty */
  for (t = now(); live(0) && since(t) < 3000;) wdt_reset();
  fault(live(0) ? live(1) ? 5 : 1 : 2);                 /* 1 or 2: the other relay has switched the motors off. 5: both stick */
}

static void fault(uint8_t n) {
  both_off();
  state = FAULT;                                        /* until the box is switched off and on again */
  SAY("#fault ");
  number(n);
  put('\n');
}

/* waits, but goes on asking and listening. 0 if something switched off in the meantime */
static uint8_t serve(void);
static uint8_t pause_ms(uint16_t n) {
  for (uint16_t t = now(); since(t) < n;) if (!serve()) return 0;
  return 1;
}

/* a relay whose contacts are welded together must be found before the motors get power */
static void start(void) {
  state = TEST;
  SAY("#test\n");                                       /* said before the motors can have power, so that a stop from now on waits for us */
  if (live(0)) { fault(1); return; }                    /* power behind relay 1 although it is open */
  for (uint16_t t = now(); live(1);) {                  /* the motor side may need a moment to empty */
    if (!serve()) return;
    if (since(t) > 3000) { fault(2); return; }
  }
  relay(K1, 1);
  for (uint16_t t = now(); since(t) < 12;) {            /* until it has surely closed, look at nothing else */
    wdt_reset();
    if (opened) { off(opened, OFF); return; }
    if (live(1)) { fault(2); return; }                  /* power behind relay 2 although it is open: relay 1 opens again at once */
  }
  if (!pause_ms(18)) return;
  if (live(1)) { fault(2); return; }
  if (!live(0)) { fault(3); return; }                   /* no battery, or relay 1 does not close */
  relay(K2, 1);
  if (!pause_ms(30)) return;
  if (!live(1)) { fault(4); return; }                   /* relay 2 does not close */
  ATOMIC_BLOCK(ATOMIC_RESTORESTATE) if (!opened && left) state = ON;
  if (state == ON) { PORTB |= _BV(PB5); SAY("#on\n"); }
}

static void read_line(void) {
  uint8_t got[32], n = in_n, c = in[0];
  if (n && in[n - 1] == '\r') n--;
  if (c == '!' && n == 1) {
    open_question = 0;
    if (state == ON || state == TEST) { off(3, OFF); } else left = 0;
  } else if (c == '=' && n == 17 && open_question && unhex(in + 1, got, 8)) {
    uint8_t differs = 0;
    for (uint8_t i = 0; i < 8; i++) differs |= got[i] ^ want[i];
    open_question = 0;                                  /* one try for each question */
    uint16_t age = since(asked_at);
    if (!differs && age < WINDOW)
      ATOMIC_BLOCK(ATOMIC_RESTORESTATE) if (left || state == OFF) left = WINDOW - age;      /* what has run out stays out */
  }
  in_n = 0;
  line_ready = 0;
}

static uint8_t serve(void) {
  wdt_reset();
  if (opened) { off(opened, OFF); return 0; }
  if (line_ready) read_line();
  if (have_key) {
    if (!open_question && !made) make();
    if (since(asked_at) >= (open_question ? WINDOW : EVERY)) ask();
  }
  sleep_mode();                                         /* until the next letter or millisecond. Without interrupts it never wakes up, and the chip restarts */
  return state == ON || state == TEST;
}

/* ------------------------------------------------------------------ start of the program */
static void new_key(void) {                             /* only while the green button is held during the start */
  uint8_t k[33];
  SAY("#key wait\n");
  for (uint16_t t = now(); since(t) < 20000 && !GREEN;) {
    wdt_reset();
    if (!line_ready) continue;
    uint8_t n = in_n, good = in[0] == 'K' && (n == 65 || (n == 66 && in[65] == '\r')) && unhex(in + 1, k, 32);
    in_n = 0;
    line_ready = 0;
    if (!good) continue;
    k[32] = 0xa5;
    for (uint8_t i = 0; i < 32; i++) k[32] ^= k[i];
    for (uint8_t i = 0; i < 33; i++) { eeprom_update_byte((uint8_t *)(uintptr_t)(8 + i), k[i]); wdt_reset(); }
    SAY("#key saved\n");
  }
}

int main(void) {
  MCUSR = 0;
  wdt_enable(WDTO_30MS);                                /* if the program hangs, the chip restarts, and a restart means: off */
  both_off();
  DDRD = _BV(K1) | _BV(K2) | _BV(PD1);                  /* first the level, then the direction: the relays do not twitch */
  PORTD |= _BV(PD2) | _BV(PD3) | _BV(PD6);              /* buttons: a broken wire reads as "open" */
  DDRB = _BV(PB5);
  ADCSRA = _BV(ADEN) | _BV(ADPS2) | _BV(ADPS1) | _BV(ADPS0);
  TCCR2A = _BV(WGM21);                                  /* 1 ms */
  OCR2A = 249;
  TIMSK2 = _BV(OCIE2A);
  TCCR2B = _BV(CS22);
  UCSR0A = _BV(U2X0);
  UBRR0 = (F_CLOCK / 4 / BAUD_RATE - 1) / 2;
  UCSR0C = _BV(UCSZ01) | _BV(UCSZ00);
  UCSR0B = _BV(RXCIE0) | _BV(RXEN0) | _BV(TXEN0);
  sei();
  boot = eeprom_read_dword((const uint32_t *)0) + 1;    /* no question is ever asked twice, also after a restart */
  wdt_reset();
  eeprom_update_dword((uint32_t *)0, boot);
  wdt_reset();
  for (uint16_t t = now(); since(t) < 20;) wdt_reset();
  if (!GREEN) new_key();
  uint8_t sum = 0xa5;
  for (uint8_t i = 0; i < 32; i++) sum ^= key[i] = eeprom_read_byte((const uint8_t *)(uintptr_t)(8 + i));
  have_key = sum == eeprom_read_byte((const uint8_t *)40);
  prepare();
  SAY("#hello stopbox 1 start ");
  number(boot);
  if (!have_key) SAY(" no key");
  put('\n');
  uint16_t pressed = 0, blink = now();
  uint8_t down = 1;                                     /* a button that is stuck since before the start does not count */
  asked_at = now();
  for (;;) {
    if (serve()) continue;
    uint8_t g = !GREEN;
    if (g && !down) pressed = now();
    if (!g && down && state == OFF && pressed) {        /* the motors start when the button is let go: a stuck one starts nothing */
      uint16_t held = since(pressed);
      if (held < 50 || held > 3000) SAY("#not press\n");
      else if (LOOP_OPEN) SAY("#not button\n");
      else if (!left) SAY("#not answer\n");
      else start();
    }
    if (g != down) { down = g; pause_ms(0); for (uint16_t t = now(); since(t) < 10;) serve(); }     /* it bounces for a few ms */
    if (since(blink) >= (state == FAULT ? 100 : 1000)) { blink = now(); PORTB ^= _BV(PB5); }
  }
}

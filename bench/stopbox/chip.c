/* The chip of the stop box, simulated cycle by cycle with simavr, with its relays, buttons, battery and motors around it.
   Used from Python (bench/stopbox/chip.py) as a small library. */
#include <simavr/avr_adc.h>
#include <simavr/avr_eeprom.h>
#include <simavr/avr_extint.h>
#include <simavr/avr_ioport.h>
#include <simavr/avr_uart.h>
#include <simavr/sim_avr.h>
#include <simavr/sim_elf.h>
#include <simavr/sim_time.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define PORTD_AT 0x2b
#define DDRD_AT 0x2a

typedef struct { uint64_t at; int32_t what, value; } event_t;      /* what: 1 letter sent, 2 relay pins (bit 0: relay 1, bit 1: relay 2), 3 the chip restarted, 4 motor side has power */

typedef struct {
  avr_t *avr;
  avr_irq_t *to_uart, *pin[8], *adc[2];
  event_t ev[4096];
  int n;
  int coil, contact[2], stuck[2], battery, motors;      /* stuck: 1 welded, -1 never closes */
  uint64_t change_at[2], open_ns, close_ns;
  double motor_v, tau;
  int level[8];
  uint64_t last;
} box_t;

static void log_quiet(avr_t *a, const int level, const char *f, va_list ap) { (void)a; (void)level; (void)f; (void)ap; }

static void no_sleep(avr_t *a, avr_cycle_count_t n) { (void)a; (void)n; }        /* as fast as this computer can */

static void add(box_t *b, int what, int value) {
  if (b->n < 4096) { b->ev[b->n].at = b->avr->cycle; b->ev[b->n].what = what; b->ev[b->n].value = value; b->n++; }
}
static void letter(struct avr_irq_t *irq, uint32_t v, void *p) { (void)irq; add(p, 1, v); }

static void volts(box_t *b) {
  uint64_t now = b->avr->cycle;
  double dt = (now - b->last) / 16e6;
  b->last = now;
  int k1 = b->contact[0], k2 = b->contact[1];
  if (b->battery && k1 && k2) b->motor_v = 12.0;
  else b->motor_v *= 1.0 - (dt / b->tau > 1 ? 1 : dt / b->tau);
  double node = b->battery && k1 ? 12.0 : k2 ? b->motor_v : 0.0;
  int on = b->battery && k1 && k2;
  if (on != b->motors) { b->motors = on; add(b, 4, on); }
  avr_raise_irq(b->adc[0], (uint32_t)(node / 3 * 1000));
  avr_raise_irq(b->adc[1], (uint32_t)(b->motor_v / 3 * 1000));
}

/* a button pulls its pin harder than the pull-up inside the chip */
static void buttons(box_t *b) {
  avr_ioport_external_t e = {.name = 'D', .mask = 1 << 2 | 1 << 3 | 1 << 6, .value = b->level[2] << 2 | b->level[3] << 3 | b->level[6] << 6};
  avr_ioctl(b->avr, AVR_IOCTL_IOPORT_SET_EXTERNAL('D'), &e);
  for (int i = 2; i < 7; i++) if (i < 4 || i == 6) {
    avr_raise_irq(b->pin[i], !b->level[i]);    /* simavr passes on changes only, also after a restart, which has forgotten everything */
    avr_raise_irq(b->pin[i], b->level[i]);
  }
}
/* what simavr forgets when the chip starts again */
static void again(box_t *b) {
  for (int i = 0; i < 2; i++) avr_extint_set_strict_lvl_trig(b->avr, i, 0);        /* not used here, and very slow to simulate */
  buttons(b);
}
box_t *box_new(const char *elf, double open_ms, double close_ms, double tau) {
  avr_global_logger_set(log_quiet);
  box_t *b = calloc(1, sizeof *b);
  elf_firmware_t f = {{0}};
  if (elf_read_firmware(elf, &f)) return 0;
  f.frequency = 16000000;
  b->avr = avr_make_mcu_by_name("atmega328p");
  avr_init(b->avr);
  avr_load_firmware(b->avr, &f);
  b->avr->vcc = b->avr->avcc = b->avr->aref = 5000;
  b->avr->log = LOG_NONE;
  b->avr->sleep = no_sleep;
  uint32_t flags = 0;
  avr_ioctl(b->avr, AVR_IOCTL_UART_SET_FLAGS('0'), &flags);
  avr_irq_register_notify(avr_io_getirq(b->avr, AVR_IOCTL_UART_GETIRQ('0'), UART_IRQ_OUTPUT), letter, b);
  b->to_uart = avr_io_getirq(b->avr, AVR_IOCTL_UART_GETIRQ('0'), UART_IRQ_INPUT);
  for (int i = 0; i < 8; i++) b->pin[i] = avr_io_getirq(b->avr, AVR_IOCTL_IOPORT_GETIRQ('D'), i);
  for (int i = 0; i < 2; i++) b->adc[i] = avr_io_getirq(b->avr, AVR_IOCTL_ADC_GETIRQ, ADC_IRQ_ADC0 + i);
  b->battery = 1;
  b->open_ns = open_ms * 16000;
  b->close_ns = close_ms * 16000;
  b->tau = tau;
  b->level[2] = 1;                             /* green not pressed; red not pressed, hold button held */
  again(b);
  return b;
}

static void level(box_t *b, int pin, int v) { b->level[pin] = v; buttons(b); }

void box_set(box_t *b, const char *what, int v) {
  if (!strcmp(what, "green")) level(b, 2, !v);
  else if (!strcmp(what, "red")) level(b, 3, v);
  else if (!strcmp(what, "hold")) level(b, 6, !v);
  else if (!strcmp(what, "stuck1")) b->stuck[0] = v;
  else if (!strcmp(what, "stuck2")) b->stuck[1] = v;
  else if (!strcmp(what, "battery")) b->battery = v;
}

void box_send(box_t *b, const uint8_t *s, int n) { for (int i = 0; i < n; i++) avr_raise_irq(b->to_uart, s[i]); }

/* the program hangs: it runs in a circle from now on. dead: the interrupts are off as well */
void box_hang(box_t *b, int dead) {
  uint32_t at = b->avr->flashend - 1;          /* an empty place */
  b->avr->flash[at] = 0xff; b->avr->flash[at + 1] = 0xcf;      /* rjmp to itself */
  b->avr->pc = at;
  if (dead) b->avr->sreg[S_I] = 0;
}

void box_reset(box_t *b) { avr_reset(b->avr); again(b); add(b, 3, 0); }
void box_eeprom(box_t *b, uint8_t *to, int write) {
  avr_eeprom_desc_t d = {.ee = to, .offset = 0, .size = 64};
  avr_ioctl(b->avr, write ? AVR_IOCTL_EEPROM_SET : AVR_IOCTL_EEPROM_GET, &d);
}
uint64_t box_cycle(box_t *b) { return b->avr->cycle; }
int box_peek(box_t *b, int at) { return b->avr->data[at]; }            /* one byte of its memory, to look at and to change */
void box_poke(box_t *b, int at, int value) { b->avr->data[at] = value; }
int box_events(box_t *b, event_t *to, int max) {
  int n = b->n < max ? b->n : max;
  memcpy(to, b->ev, n * sizeof *to);
  b->n = 0;
  return n;
}

int box_run(box_t *b, uint64_t cycles) {
  avr_t *a = b->avr;
  uint64_t end = a->cycle + cycles, next = a->cycle;
  while (a->cycle < end) {
    uint32_t was = a->pc;
    int st = avr_run(a);
    if (st == cpu_Done || st == cpu_Crashed) return -1;
    if (a->pc == 0 && was != 0) {
      add(b, 3, 1);
      again(b);
    }
    int coil = 0;
    for (int i = 0; i < 2; i++) if (a->data[DDRD_AT] & (1 << (4 + i)) && !(a->data[PORTD_AT] & (1 << (4 + i)))) coil |= 1 << i;
    if (coil != b->coil) {
      for (int i = 0; i < 2; i++) if ((coil ^ b->coil) & (1 << i)) b->change_at[i] = a->cycle + (coil & (1 << i) ? b->close_ns : b->open_ns);
      b->coil = coil;
      add(b, 2, coil);
    }
    if (a->cycle >= next) {                    /* the world around it, ten times in each millisecond */
      next = a->cycle + 1600;
      for (int i = 0; i < 2; i++) {
        if (a->cycle >= b->change_at[i]) b->contact[i] = b->coil >> i & 1;
        if (b->stuck[i]) b->contact[i] = b->stuck[i] > 0;
      }
      volts(b);
    }
  }
  return b->n;
}

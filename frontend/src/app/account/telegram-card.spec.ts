import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { provideRouter } from '@angular/router';
import { TelegramCard, parseChatId } from './telegram-card';

const URL = '/api/profiles/telegram';
const STATUS = { configured: true, bot_username: 'jw_bot', chat_id: null as number | null };

describe('parseChatId', () => {
  it.each([
    [' 418552907 ', 418552907],
    ['-1001234567890', -1001234567890],
    ['0', null],
    ['', null],
    ['@me', null],
    ['1.5', null],
    ['9999999999999999', null],
  ])('%s', (text, id) => expect(parseChatId(text)).toBe(id));
});

describe('TelegramCard', () => {
  async function render(status: object | null = STATUS) {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    const snack = vi.spyOn(TestBed.inject(MatSnackBar), 'open');
    const http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(TelegramCard);
    const el = fixture.nativeElement as HTMLElement;
    const settle = async () => {
      TestBed.tick();
      await new Promise((r) => setTimeout(r));
      TestBed.tick();
      fixture.detectChanges();
    };
    const load = async (s: object | null) => {
      await settle();
      http.expectOne(URL).flush(s, s ? undefined : { status: 500, statusText: 'x' });
      await settle();
    };
    await load(status);
    const save = async (text: string) => {
      el.querySelector<HTMLInputElement>('#chat-id')!.value = text;
      el.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
      await settle();
    };
    const button = (text: string) =>
      [...el.querySelectorAll('button')].find((b) => b.textContent!.trim() === text);
    return { el, http, snack, settle, load, save, button };
  }

  it('saves and removes the chat id', async () => {
    const t = await render();
    const state = () => t.el.querySelector('[role="status"]')!.textContent;
    expect(state()).toContain('Not set');
    expect(t.button('Remove')).toBeUndefined();
    expect(t.el.querySelector('ol a')!.getAttribute('href')).toBe('https://t.me/jw_bot');
    await t.save('@me');
    expect(t.el.querySelector('[role="alert"]')!.textContent).toContain('A chat id is a number');
    t.http.expectNone(URL);
    await t.save('-100123');
    let req = t.http.expectOne({ url: URL, method: 'PUT' });
    expect(req.request.body).toEqual({ chat_id: -100123 });
    req.flush({ ...STATUS, chat_id: -100123 });
    await t.settle();
    expect(state()).toContain('Messages go to chat -100123.');
    expect(t.el.querySelector('[role="alert"]')).toBeNull();
    expect(t.snack.mock.lastCall![0]).toBe('Telegram chat saved.');
    t.button('Remove')!.click();
    req = t.http.expectOne({ url: URL, method: 'PUT' });
    expect(req.request.body).toEqual({ chat_id: null });
    req.flush(STATUS);
    await t.settle();
    expect(state()).toContain('Not set');
  });

  it('a failed save keeps the text', async () => {
    const t = await render();
    await t.save('42');
    t.http.expectOne({ url: URL, method: 'PUT' }).flush('x', { status: 500, statusText: 'x' });
    await t.settle();
    expect(t.snack.mock.lastCall![0]).toBe('Could not save the chat id');
    expect(t.el.querySelector<HTMLInputElement>('#chat-id')!.value).toBe('42');
  });

  it('no bot on the server: a note and no field; unknown bot name: no link', async () => {
    const t = await render({ ...STATUS, configured: false, bot_username: null });
    expect(t.el.textContent).toContain('Ask your admin to set the bot token.');
    expect(t.el.querySelector('input')).toBeNull();
    TestBed.resetTestingModule();
    const u = await render({ ...STATUS, bot_username: null });
    expect(u.el.querySelector('ol a')).toBeNull();
    expect(u.el.textContent).toContain('the bot your admin named');
  });

  it('error and retry', async () => {
    const t = await render(null);
    expect(t.el.querySelector('[role="alert"]')!.textContent).toContain('Could not load');
    t.button('Retry')!.click();
    await t.load(STATUS);
    expect(t.el.querySelector('#chat-id')).not.toBeNull();
  });
});

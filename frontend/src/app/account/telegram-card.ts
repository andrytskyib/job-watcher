import { Component, inject, signal } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ApiService } from '../api.service';

/** As the server checks it: a whole number, not 0, at most 52 bits; negative for groups. */
export function parseChatId(text: string): number | null {
  const n = /^-?\d{1,16}$/.test(text.trim()) ? Number(text) : 0;
  return n && Math.abs(n) <= 2 ** 52 ? n : null;
}

/** MU-6 of docs/UI_DESIGN.md: your chat id. */
@Component({
  selector: 'app-telegram-card',
  imports: [RouterLink],
  template: `
    <h2 id="telegram-h">Telegram notifications</h2>
    @if (status.isLoading()) {
      <div class="bar" role="progressbar" aria-label="Loading Telegram status"><i></i></div>
    }
    @if (status.error()) {
      <p class="note err" role="alert">
        Could not load the Telegram status.
        <button class="btn-t" type="button" (click)="status.reload()">Retry</button>
      </p>
    } @else if (status.hasValue()) {
      @let s = status.value();
      @if (!s.configured) {
        <p class="note warn">
          Telegram is not set up on this server, so no messages are sent. Ask your admin to set the
          bot token.
        </p>
      } @else {
        <p class="state" role="status">
          @if (s.chat_id !== null) {
            <span class="chip ok">Connected</span> Messages go to chat {{ s.chat_id }}.
          } @else {
            <span class="chip">Not set</span> No messages are sent until you add your chat id.
          }
        </p>
        <ol>
          <li>
            Open
            @if (s.bot_username; as bot) {
              <a [href]="'https://t.me/' + bot" target="_blank" rel="noreferrer">&#64;{{ bot }}</a>
            } @else {
              the bot your admin named
            }
            in Telegram and press <em>Start</em>.
          </li>
          <li>Find your chat id: a bot such as &#64;userinfobot replies with it.</li>
          <li>Paste it below.</li>
        </ol>
        <form novalidate (submit)="$event.preventDefault(); save(chat.value)">
          <div class="field">
            <label for="chat-id">Chat id</label>
            <input
              #chat
              id="chat-id"
              inputmode="numeric"
              autocomplete="off"
              [value]="s.chat_id ?? ''"
              [attr.aria-invalid]="invalid() || null"
              aria-describedby="chat-hint"
            />
            @if (invalid()) {
              <span class="ferr" id="chat-hint" role="alert"
                >A chat id is a number, like 418552907, or -1001234567890 for a group.</span
              >
            } @else {
              <span class="small muted" id="chat-hint">A number; group chats start with -.</span>
            }
          </div>
          <div class="row">
            <button class="btn" type="submit" [disabled]="busy()">Save</button>
            @if (s.chat_id !== null) {
              <button class="btn-t" type="button" [disabled]="busy()" (click)="set(null)">
                Remove
              </button>
            }
          </div>
        </form>
        <p class="small muted">
          One message per run for each profile with Telegram on: choose them in
          <a routerLink="/profiles">Filter profiles</a>.
        </p>
      }
    }
  `,
  styles: `
    h2,
    p {
      margin: 0;
    }
    h2 {
      font-size: 18px;
      line-height: 24px;
      font-weight: 500;
    }
    ol {
      margin: 0;
      padding-left: 20px;
    }
    form {
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .field {
      max-width: 320px;
    }
    .state,
    .row {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }
  `,
})
export class TelegramCard {
  private readonly api = inject(ApiService);
  private readonly snack = inject(MatSnackBar);

  protected readonly status = rxResource({ stream: () => this.api.telegramStatus() });
  protected readonly invalid = signal(false);
  protected readonly busy = signal(false);

  protected async save(text: string): Promise<void> {
    const id = parseChatId(text);
    this.invalid.set(id === null);
    if (id !== null) await this.set(id);
  }

  protected async set(id: number | null): Promise<void> {
    if (this.busy()) return;
    this.busy.set(true);
    try {
      this.status.set(await firstValueFrom(this.api.setTelegramChat(id)));
      this.invalid.set(false);
      this.snack.open(id === null ? 'Telegram chat removed.' : 'Telegram chat saved.', 'OK', {
        duration: 3000,
      });
    } catch {
      this.snack.open('Could not save the chat id', 'OK', { duration: 5000 });
    } finally {
      this.busy.set(false);
    }
  }
}

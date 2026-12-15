// Test target for no-html-sinks.yaml: `semgrep --test security/semgrep` (run by sast.sh).
declare const el: HTMLElement, s: string, sanitizer: any, renderer: any, range: Range;

// ruleid: no-html-sinks
el.innerHTML = s;
// ruleid: no-html-sinks
el.innerHTML += s;
// ruleid: no-html-sinks
el.outerHTML = s;
// ruleid: no-html-sinks
el['innerHTML'] = s;
// ruleid: no-html-sinks
renderer.setProperty(el, 'innerHTML', s);
// ruleid: no-html-sinks
Object.assign(el, { innerHTML: s });
// ruleid: no-html-sinks
sanitizer.bypassSecurityTrustHtml(s);
// ruleid: no-html-sinks
import { DomSanitizer } from '@angular/platform-browser';
// ruleid: no-html-sinks
el.insertAdjacentHTML('beforeend', s);
// ruleid: no-html-sinks
(el as any).setHTMLUnsafe(s);
// ruleid: no-html-sinks
range.createContextualFragment(s);
// ruleid: no-html-sinks
document.write(s);
// ruleid: no-html-sinks
document.writeln(s);
// ruleid: no-html-sinks
document.execCommand('insertHTML', false, s);
// ruleid: no-html-sinks
Document.parseHTMLUnsafe(s);
// ruleid: no-html-sinks
el.append(...new DOMParser().parseFromString(s, 'text/html').body.childNodes);
// ruleid: no-html-sinks
if (el.innerHTML === s) console.log(s); // any mention is flagged on purpose

// ok: no-html-sinks
el.textContent = s;
// ok: no-html-sinks
const inner = s.length; // a word that merely starts with "inner"

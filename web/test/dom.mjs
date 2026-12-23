// Enough of the DOM for app.js to build a view under node and for a test to find, type into and
// press what it built. Import it before calling into the app; app.mjs's stand-ins stay for the rest.
import "./app.mjs";

export const made = [];

export class FakeNode extends EventTarget {
  constructor(tag) {
    super();
    this.tagName = tag;
    this.children = [];
    this.dataset = {};
    this.style = { setProperty() {} };
    this.text = "";
    this.hidden = false;
    made.push(this);
  }
  get value() { return this.text; }
  set value(v) { this.text = String(v); }
  setAttribute(k, v) { this[k] = v; }
  append(...children) { this.children.push(...children); }
  remove() {}
  focus() {}
  select() {}
  click() { this.dispatchEvent(new Event("click")); }
  querySelector() { return null; }
  get classList() {
    const node = this;
    const list = () => String(node.class ?? "").split(" ").filter(Boolean);
    return {
      add: (c) => void (node.class = [...new Set([...list(), c])].join(" ")),
      remove: (c) => void (node.class = list().filter((x) => x !== c).join(" ")),
      contains: (c) => list().includes(c),
    };
  }
  getBoundingClientRect() { return { left: 0, top: 0, width: 40, height: 40 }; }
}

globalThis.Node = FakeNode;
globalThis.SVGElement = class {};
document.createElement = (tag) => new FakeNode(tag);
document.createElementNS = (_, tag) => new FakeNode(tag);
document.body = new FakeNode("body");
document.removeEventListener = () => {};
document.contains = () => true;
Object.assign(globalThis.window, { innerWidth: 1280, innerHeight: 800 });

/** The elements built since the last call, as `find(tag, test)` looks them up. */
export function fresh() {
  made.length = 0;
  return (tag, test = () => true) => made.find((n) => n.tagName === tag && test(n));
}

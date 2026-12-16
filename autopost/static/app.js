"use strict";
const $ = (s) => document.querySelector(s);
const state = { user: null, options: null, drafts: [], jobs: [], timer: 0 };
const STATUS = { draft: "Chờ duyệt", publishing: "Cần kiểm tra", published: "Đã đăng" };
const isAdmin = () => state.user.role === "admin";

// Tạo phần tử; nội dung luôn là text nên không chèn được HTML lạ.
function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") el.className = value;
    else if (key.startsWith("aria-")) el.setAttribute(key, value);
    else el[key] = value;
  }
  el.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

async function api(path, body) {
  let res;
  const type = body instanceof Blob ? body.type || "application/pdf" : "application/json";
  try {
    res = await fetch("/api/" + path, body === undefined ? {} : {
      method: "POST", body: body instanceof Blob ? body : JSON.stringify(body),
      headers: { "Content-Type": type, "X-AutoPost": "1" },
    });
  } catch {
    throw new Error("Không kết nối được máy chủ.");
  }
  const data = await res.json();
  if (!res.ok) {
    if (res.status === 401 && state.user) { state.user = null; start(); }
    throw new Error(data.error);
  }
  return data;
}

function toast(message) {
  $("#toast").textContent = message;
  $("#toast").classList.add("on");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => $("#toast").classList.remove("on"), 5000);
}

// Chạy thao tác của nút: khóa nút khi đang xử lý, báo lỗi nếu có.
async function act(button, label, func) {
  const old = button.textContent;
  button.disabled = true;
  button.textContent = label;
  try { await func(); } catch (e) { toast(e.message); }
  button.disabled = false;
  button.textContent = old;
}

function ask(title, content, confirm, danger) {
  const dialog = $("#dialog");
  return new Promise((resolve) => {
    dialog.returnValue = "";
    dialog.replaceChildren(h("form", { method: "dialog" },
      h("h2", {}, title), content,
      h("div", { class: "row" },
        h("button", { class: "btn", value: "", formNoValidate: true }, "Hủy"),
        h("button", { class: "btn " + (danger ? "danger" : "primary"), value: "yes" }, confirm))));
    dialog.onclose = () => resolve(dialog.returnValue === "yes" ? new FormData(dialog.querySelector("form")) : null);
    dialog.showModal();
  });
}

const chips = (name, items, checked) => h("div", { class: "chips" }, items.map((i) =>
  h("label", { class: "chip" },
    h("input", { type: "radio", name, value: i.id, checked: i.id === checked }), h("span", {}, i.name))));
const head = (title, sub) => h("div", { class: "head" }, h("h1", {}, title), h("p", { class: "muted" }, sub));
const imageUrl = (d, file) => `/api/drafts/${d.name}/images/${file}?v=${d.revision.slice(0, 12)}`;
const when = (name) => `${name.slice(9, 11)}:${name.slice(11, 13)}, ${name.slice(6, 8)}/${name.slice(4, 6)}/${name.slice(0, 4)}`;

function loginView(setup) {
  const button = h("button", { class: "btn primary" }, setup ? "Tạo tài khoản" : "Đăng nhập");
  const form = h("form", { class: "panel stack" },
    h("img", { class: "login-logo", src: "/logo.jpg", alt: "KHÓI Architecture Studio" }),
    h("div", { class: "login-title" }, h("h1", {}, setup ? "Tạo quản trị viên" : "KHOIARC Studio"),
      h("p", { class: "muted" }, setup
        ? "Đây là tài khoản đầu tiên, có quyền duyệt bài và thêm thành viên."
        : "Hệ thống nội dung của KHÓI Architects. Đăng nhập để tạo và duyệt bài.")),
    h("label", { class: "field" }, "Tên đăng nhập",
      h("input", { type: "text", name: "name", autocomplete: "username", required: true, maxLength: 30 })),
    h("label", { class: "field" }, "Mật khẩu",
      h("input", { type: "password", name: "password", required: true, minLength: setup ? 8 : 1,
        autocomplete: setup ? "new-password" : "current-password" })),
    button);
  form.onsubmit = (e) => {
    e.preventDefault();
    act(button, "Đang xử lý…", async () => {
      await api(setup ? "setup" : "login", Object.fromEntries(new FormData(form)));
      await start();
    });
  };
  $("#app").replaceChildren(h("div", { class: "login" }, form));
}

const CREATE_TABS = [["#/create", "Tạo bài và ảnh mới"], ["#/reference", "Từ bài tham khảo"], ["#/pdf", "Từ ảnh trong PDF"]];
const onCreatePage = () => CREATE_TABS.some(([href]) => href === location.hash);

function createTabs() {
  return h("nav", { class: "tabs", "aria-label": "Cách tạo bài" },
    CREATE_TABS.map(([href, label]) => h("a", { href, class: location.hash === href ? "on" : "" }, label)));
}

function pdfView() {
  const o = state.options;
  const grid = h("div", { class: "picks" });
  const status = h("p", { class: "muted small" });
  const button = h("button", { class: "btn primary" }, "Viết bài từ ảnh đã chọn");
  const draw = () => {
    const pdf = state.pdf;
    button.disabled = !pdf?.picked.length;
    status.textContent = pdf
      ? `Tìm thấy ${pdf.images.length} ảnh, đã chọn ${pdf.picked.length}/${o.max_images}. Số trên ảnh là thứ tự đăng.`
      : "PDF tối đa 100 MB. Ảnh nhỏ hơn 400 px như logo, biểu tượng được bỏ qua.";
    grid.replaceChildren(...(pdf?.images || []).map((file, i) => {
      const order = pdf.picked.indexOf(file) + 1;
      return h("button", { type: "button", class: "pick", "aria-pressed": String(order > 0), "aria-label": "Ảnh " + (i + 1), onclick: () => {
        if (order) pdf.picked.splice(order - 1, 1);
        else if (pdf.picked.length < o.max_images) pdf.picked.push(file);
        else toast(`Mỗi bài tối đa ${o.max_images} ảnh.`);
        draw();
        grid.children[i].focus();
      } }, h("img", { src: `/api/pdfs/${pdf.id}/${file}`, alt: "", loading: "lazy" }), order > 0 && h("b", {}, order));
    }));
  };
  const file = h("input", { type: "file", accept: "application/pdf,.pdf", onchange: async () => {
    const chosen = file.files[0];
    if (!chosen) return;
    if (chosen.size > 100 * 1024 * 1024) { toast("File lớn hơn 100 MB."); return; }
    file.disabled = true;
    status.textContent = "Đang tải lên và tách ảnh…";
    try { state.pdf = { ...await api("pdfs", chosen), picked: [] }; } catch (e) { toast(e.message); }
    file.disabled = false;
    draw();
  } });
  const form = h("form", { class: "create" },
    h("div", { class: "panel stack" }, h("label", { class: "field" }, "File PDF của bạn", file), status, grid),
    h("div", { class: "panel stack sticky" },
      h("label", { class: "field" }, "Văn phong",
        h("select", { name: "style" }, o.styles.map((s) => h("option", { value: s.id }, `${s.name}: ${s.voice_name.toLowerCase()}`)))),
      h("label", { class: "field" }, "Loại ảnh",
        h("select", { name: "kind" }, o.photo_kinds.map((k) => h("option", { value: k.id }, k.name)))),
      h("label", { class: "field" }, "Thông tin công trình",
        h("textarea", { name: "topic", rows: 5, maxLength: 1500, placeholder: "Ví dụ: nhà phố 80 m² tại Hà Đông, gia đình 4 người" })),
      h("label", { class: "check" }, h("input", { type: "checkbox", name: "owned", required: true }),
        "Đây là ảnh của KHÓI hoặc ảnh tôi được phép sử dụng"),
      button,
      h("p", { class: "muted small" }, "Ảnh trong bài được giữ nguyên. Có thể đổi góc nhìn, vật liệu ở mục Chờ duyệt.")));
  form.onsubmit = (e) => {
    e.preventDefault();
    act(button, "Đang gửi…", async () => {
      const data = new FormData(form);
      await api("pdfs/draft", { id: state.pdf.id, images: state.pdf.picked, style: data.get("style"),
        kind: data.get("kind"), topic: data.get("topic"), owned: data.has("owned") });
      toast("Đã nhận yêu cầu. Bài sẽ nằm trong mục Chờ duyệt.");
      await poll();
    });
  };
  draw();
  return [head("Tạo bài viết", "Dùng ảnh công trình hoặc phối cảnh của bạn, AI viết bài theo ảnh."), createTabs(), form];
}

const MAX_REFS = 4;

function refView() {
  const o = state.options;
  const ref = state.ref || (state.ref = { id: "", images: [], picked: [], url: "" });
  const textBox = h("textarea", { name: "reference", rows: 9, required: true, minLength: 50, maxLength: 10000,
    placeholder: "Dán phần chữ của bài mẫu, hoặc lấy tự động từ link website ở trên" });
  const grid = h("div", { class: "picks" });
  const status = h("p", { class: "muted small" });
  const draw = () => {
    status.textContent = ref.images.length
      ? `Có ${ref.images.length} ảnh, đã chọn ${ref.picked.length}/${MAX_REFS} ảnh làm mẫu phong cách.`
      : "Chưa có ảnh mẫu. Có thể chỉ học văn phong từ phần chữ.";
    grid.replaceChildren(...ref.images.map((file, i) => {
      const order = ref.picked.indexOf(file) + 1;
      return h("button", { type: "button", class: "pick", "aria-pressed": String(order > 0), "aria-label": "Ảnh mẫu " + (i + 1), onclick: () => {
        if (order) ref.picked.splice(order - 1, 1);
        else if (ref.picked.length < MAX_REFS) ref.picked.push(file);
        else toast(`Chọn tối đa ${MAX_REFS} ảnh mẫu.`);
        draw();
        grid.children[i].focus();
      } }, h("img", { src: `/api/pdfs/${ref.id}/${file}`, alt: "", loading: "lazy" }), order > 0 && h("b", {}, order));
    }));
  };
  const url = h("input", { type: "url", value: ref.url, placeholder: "https://… (website, blog; không nhận link Facebook)" });
  const fetchBtn = h("button", { type: "button", class: "btn" }, "Lấy bài");
  fetchBtn.onclick = () => act(fetchBtn, "Đang đọc trang…", async () => {
    const data = await api("refs/url", { url: url.value });
    Object.assign(ref, { id: data.id, images: data.images, picked: data.images.slice(0, MAX_REFS), url: url.value });
    if (data.text) textBox.value = data.text;
    toast(`Đã lấy ${data.text.length} ký tự và ${data.images.length} ảnh.`);
    draw();
  });
  const file = h("input", { type: "file", accept: "image/jpeg,image/png", multiple: true, onchange: async () => {
    file.disabled = true;
    for (const chosen of file.files) {
      if (chosen.size > 15 * 1024 * 1024) { toast(chosen.name + ": lớn hơn 15 MB."); continue; }
      try {
        const data = await api("refs/image" + (ref.id ? "?id=" + ref.id : ""), chosen);
        const added = data.images.filter((n) => !ref.images.includes(n));
        Object.assign(ref, { id: data.id, images: data.images });
        for (const n of added) if (ref.picked.length < MAX_REFS) ref.picked.push(n);
      } catch (e) { toast(chosen.name + ": " + e.message); }
    }
    file.value = "";
    file.disabled = false;
    draw();
  } });
  const useResult = (search, r) => {
    Object.assign(ref, { id: search.id, images: r.images, picked: r.images.slice(0, MAX_REFS), url: r.url });
    textBox.value = r.text;
    url.value = r.url;
    draw();
    textBox.scrollIntoView({ behavior: "smooth", block: "center" });
    toast("Đã chọn bài mẫu. Kiểm tra phần chữ, ảnh rồi bấm Tạo bản nháp.");
  };
  const searchPanel = searchBox(useResult);
  const button = h("button", { class: "btn primary" }, "Tạo bản nháp");
  const form = h("form", { class: "create" },
    h("div", { class: "stack" },
      searchPanel,
      h("div", { class: "panel stack" },
        h("label", { class: "field" }, "Link bài mẫu (không bắt buộc)", h("div", { class: "row" }, url, fetchBtn)),
        h("label", { class: "field" }, "Phần chữ của bài mẫu", textBox),
        h("p", { class: "muted small" }, "AI học giọng điệu và bố cục rồi viết bài mới. Câu chữ của bài gốc không được dùng lại.")),
      h("div", { class: "panel stack" },
        h("label", { class: "field" }, "Ảnh mẫu (ảnh chụp màn hình bài Facebook, JPG/PNG)", file),
        status, grid,
        h("p", { class: "muted small" }, "AI học bảng màu, vật liệu, ánh sáng của ảnh mẫu rồi tạo thiết kế mới với bố cục khác. Ảnh mẫu không được đăng.")),
      h("fieldset", { class: "panel" }, h("legend", {}, "Góc nhìn của ảnh"),
        chips("angle", [{ id: "mixed", name: "Kết hợp nhiều góc" }, ...o.angles], "mixed"))),
    h("div", { class: "panel stack sticky" },
      h("label", { class: "field" }, "Không gian",
        h("select", { name: "space" }, o.spaces.map((s) => h("option", { value: s.id }, s.name)))),
      h("label", { class: "field" }, "Số ảnh",
        h("select", { name: "count" }, Array.from({ length: o.max_images }, (_, i) =>
          h("option", { value: i + 1, selected: i === 3 }, `${i + 1} ảnh`)))),
      h("label", { class: "field" }, "Ý chính của bài",
        h("textarea", { name: "topic", rows: 4, maxLength: 1500, placeholder: "Để trống thì theo chủ đề của bài mẫu" })),
      h("label", { class: "check" }, h("input", { type: "checkbox", name: "ack" }),
        "Ảnh mẫu chỉ để tham khảo phong cách, ảnh mới phải là thiết kế khác"),
      button,
      h("p", { class: "muted small" }, "Mỗi ảnh tính phí Gemini. Bài chỉ được đăng sau khi quản trị viên duyệt.")));
  form.onsubmit = (e) => {
    e.preventDefault();
    act(button, "Đang gửi…", async () => {
      const data = Object.fromEntries(new FormData(form));
      if (ref.picked.length && !data.ack) throw new Error("Hãy tick ô xác nhận ảnh mẫu chỉ để tham khảo phong cách.");
      await api("refs/draft", { id: ref.id, images: ref.picked, reference: data.reference, space: data.space,
        angle: data.angle, topic: data.topic, count: Number(data.count), ack: !!data.ack, source_url: ref.url });
      toast("Đã nhận yêu cầu. Bài sẽ nằm trong mục Chờ duyệt.");
      await poll();
    });
  };
  draw();
  return [head("Tạo bài viết", "Học văn phong và phong cách thiết kế của một bài mẫu, rồi viết bài mới và tạo ảnh mới."), createTabs(), form];
}

// Ô tìm kiếm: tìm trên web (học phong cách) hoặc tìm ảnh được phép dùng (giữ nguyên ảnh).
function searchBox(useResult) {
  const o = state.options;
  const s = state.search || (state.search = { mode: "web", query: "", data: null, picked: [] });
  const query = h("input", { type: "text", value: s.query, maxLength: 300,
    placeholder: "Ví dụ: nhà phố hiện đại 3 tầng gỗ óc chó ánh sáng ấm" });
  const out = h("div", { class: "stack" });
  const webBtn = h("button", { type: "button", class: "btn primary" }, "Tìm trên web");
  const freeBtn = h("button", { type: "button", class: "btn" }, "Tìm ảnh được phép dùng");
  const run = (btn, mode) => act(btn, "Đang tìm…", async () => {
    s.query = query.value;
    out.replaceChildren(h("p", { class: "muted small" }, "Đang tìm và tải ảnh, có thể mất 20-60 giây…"));
    try {
      s.data = await api("refs/search", { query: query.value, mode });
      s.mode = mode;
      s.picked = [];
    } finally { draw(); }
  });
  webBtn.onclick = () => run(webBtn, "web");
  freeBtn.onclick = () => run(freeBtn, "free");
  query.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); webBtn.click(); } };
  const thumb = (id, file) => h("img", { src: `/api/pdfs/${id}/${file}`, alt: "", loading: "lazy" });
  const draw = () => {
    const d = s.data;
    if (!d) { out.replaceChildren(); return; }
    if (s.mode === "web") {
      out.replaceChildren(
        h("p", { class: "muted small" }, d.results.length ? `Tìm thấy ${d.results.length} trang. Chọn một trang để học văn phong và phong cách; ảnh mới sẽ là thiết kế khác.` : "Không đọc được trang nào. Hãy thử từ khóa khác."),
        ...d.results.map((r) => h("div", { class: "result" },
          h("div", { class: "result-head" },
            h("div", {}, h("b", {}, r.title), h("a", { href: r.url, target: "_blank", rel: "noopener noreferrer", class: "small" }, new URL(r.url).hostname)),
            h("button", { type: "button", class: "btn", onclick: () => useResult(d, r) }, "Dùng bài này")),
          r.images.length ? h("div", { class: "thumbs" }, r.images.map((f) => thumb(d.id, f)))
            : h("p", { class: "muted small" }, "Trang này không có ảnh đủ lớn, chỉ học được văn phong."))));
      return;
    }
    const grid = h("div", { class: "picks" }, d.items.map((it, i) => {
      const order = s.picked.indexOf(it.image) + 1;
      return h("div", { class: "free" },
        h("button", { type: "button", class: "pick", "aria-pressed": String(order > 0), "aria-label": "Ảnh " + (i + 1), onclick: () => {
          if (order) s.picked.splice(order - 1, 1);
          else if (s.picked.length < o.max_images) s.picked.push(it.image);
          else toast(`Mỗi bài tối đa ${o.max_images} ảnh.`);
          draw();
        } }, thumb(d.id, it.image), order > 0 && h("b", {}, order)),
        h("p", { class: "credit" }, [it.creator, it.license].filter(Boolean).join(" · "), " ",
          h("a", { href: it.source, target: "_blank", rel: "noopener noreferrer" }, "Nguồn")));
    }));
    const style = h("select", {}, o.styles.map((st) => h("option", { value: st.id }, `${st.name}: ${st.voice_name.toLowerCase()}`)));
    const topic = h("textarea", { rows: 3, maxLength: 1500, placeholder: "Ý chính của bài (không bắt buộc)" });
    const go = h("button", { type: "button", class: "btn primary", disabled: !s.picked.length }, `Viết bài, giữ nguyên ${s.picked.length || ""} ảnh`);
    go.onclick = () => act(go, "Đang gửi…", async () => {
      await api("licensed/draft", { id: d.id, images: s.picked, style: style.value, topic: topic.value });
      toast("Đã nhận yêu cầu. Bài sẽ nằm trong mục Chờ duyệt.");
      await poll();
    });
    out.replaceChildren(
      h("p", { class: "muted small" }, d.items.length
        ? `Từ khóa: "${d.keywords}". ${d.items.length} ảnh có giấy phép Creative Commons cho phép dùng thương mại và chỉnh sửa. Nguồn ảnh được ghi bằng một dòng ngắn cuối bài (ảnh CC0 không cần).`
        : `Không có ảnh phù hợp cho "${d.keywords}". Hãy thử từ khóa khác.`),
      grid,
      d.items.length > 0 && h("div", { class: "stack free-form" },
        h("label", { class: "field" }, "Văn phong", style), topic, go,
        h("p", { class: "muted small" }, "Muốn sửa nhẹ ảnh: mở bài ở mục Chờ duyệt, dùng Đổi màu, vật liệu hoặc Đổi góc nhìn.")));
  };
  draw();
  return h("div", { class: "panel stack" },
    h("h2", {}, "Tìm bài tham khảo"),
    h("div", { class: "row" }, query, webBtn, freeBtn), out);
}

function createView(reference) {
  const o = state.options;
  const voice = h("div", { class: "voice" });
  const showVoice = (s) => voice.replaceChildren(h("b", {}, "Văn phong: " + s.voice_name), h("p", { class: "muted" }, s.voice));
  const styles = h("div", { class: "styles" }, o.styles.map((s, i) => {
    const swatch = h("span", { class: "swatch" }, s.colors.map((c) => {
      const part = h("i");
      part.style.background = c;
      return part;
    }));
    return h("label", { class: "style" },
      h("input", { type: "radio", name: "style", value: s.id, checked: i === 0, onchange: () => showVoice(s) }),
      swatch, h("div", { class: "name" }, h("b", {}, s.name), !reference && h("span", { class: "muted small" }, s.voice_name)));
  }));
  showVoice(o.styles[0]);
  const button = h("button", { class: "btn primary" }, "Tạo bản nháp");
  const form = h("form", { class: "create" },
    h("div", { class: "stack" },
      reference && h("div", { class: "panel" }, h("label", { class: "field" }, "Bài tham khảo",
        h("textarea", { name: "reference", rows: 9, required: true, minLength: 50, maxLength: 10000, placeholder: "Dán phần chữ của bài viết vào đây" })),
        h("p", { class: "muted small" }, "AI học giọng điệu và bố cục, rồi viết bài mới và tạo ảnh mới. Câu chữ và ảnh của bài gốc không được dùng lại.")),
      h("fieldset", { class: "panel" }, h("legend", {}, reference ? "Phong cách ảnh" : "Phong cách"), styles, !reference && voice),
      h("fieldset", { class: "panel" }, h("legend", {}, "Góc nhìn của ảnh"),
        chips("angle", [{ id: "mixed", name: "Kết hợp nhiều góc" }, ...o.angles], "mixed"))),
    h("div", { class: "panel stack sticky" },
      h("label", { class: "field" }, "Không gian",
        h("select", { name: "space" }, o.spaces.map((s) => h("option", { value: s.id }, s.name)))),
      h("label", { class: "field" }, "Số ảnh",
        h("select", { name: "count" }, Array.from({ length: o.max_images }, (_, i) =>
          h("option", { value: i + 1, selected: i === 3 }, `${i + 1} ảnh`)))),
      h("label", { class: "field" }, "Ý chính của bài",
        h("textarea", { name: "topic", rows: 5, maxLength: 1500,
          placeholder: "Ví dụ: nhà phố 5 m, cần nhiều ánh sáng cho gia đình có con nhỏ" })),
      button,
      h("p", { class: "muted small" }, "Mỗi ảnh tính phí Gemini. Bài chỉ được đăng sau khi quản trị viên duyệt.")));
  form.onsubmit = (e) => {
    e.preventDefault();
    act(button, "Đang gửi…", async () => {
      const data = Object.fromEntries(new FormData(form));
      await api("drafts", { ...data, count: Number(data.count) });
      toast("Đã nhận yêu cầu. Bạn có thể làm việc khác trong lúc chờ.");
      await poll();
    });
  };
  return [head("Tạo bài viết", reference
    ? "Dán một bài có văn phong bạn thích để viết bài mới theo giọng đó."
    : "Chọn phong cách, ảnh và giọng văn sẽ đi cùng nhau."), createTabs(), form];
}

function listView(published) {
  const items = state.drafts.filter((d) => (d.status === "published") === published);
  const title = published
    ? head("Đã đăng", "Các bài đã lên " + state.options.page + ".")
    : head("Chờ duyệt", "Mở từng bài để sửa, đổi góc ảnh và duyệt đăng.");
  if (!items.length) {
    return [title, h("div", { class: "panel empty" },
      h("p", {}, published ? "Chưa có bài nào được đăng." : "Không có bài nào đang chờ."),
      h("a", { href: "#/create" }, "Tạo bài viết"))];
  }
  return [title, h("div", { class: "cards" }, items.map((d) =>
    h("a", { class: "card", href: "#/draft/" + d.name },
      d.images[0] && h("img", { src: imageUrl(d, d.images[0]), alt: "", loading: "lazy" }),
      h("div", {}, h("span", { class: "tag " + d.status }, STATUS[d.status]),
        h("p", { class: "text" }, d.message),
        h("p", { class: "muted small" },
          [d.style, d.images.length + " ảnh", d.author, when(d.name)].filter(Boolean).join(" · "))))))];
}

async function draftView(name) {
  const d = await api("drafts/" + name);
  const open = d.status === "draft";
  const canEdit = open && (isAdmin() || d.author === state.user.name);
  const path = `drafts/${name}/`;
  const message = h("textarea", { rows: 20, value: d.message, readOnly: !canEdit, maxLength: 10000, "aria-label": "Nội dung bài viết" });
  const save = h("button", { class: "btn", disabled: true }, "Lưu nội dung");
  const hint = h("p", { class: "muted" });
  const approve = h("button", { class: "btn primary" }, "Duyệt và đăng");
  const dirty = () => message.value !== d.message;
  const refresh = () => {
    save.disabled = !dirty();
    approve.disabled = dirty();
    hint.textContent = dirty() ? "Lưu nội dung trước khi duyệt."
      : isAdmin() ? `Bài sẽ đăng công khai lên ${state.options.page}.` : "Bài đang chờ quản trị viên duyệt.";
  };
  message.oninput = refresh;
  draftView.dirty = dirty;
  refresh();
  const leaveOk = async () => !dirty() ||
    ask("Bỏ nội dung chưa lưu?", h("p", {}, "Phần chữ bạn vừa sửa sẽ mất."), "Bỏ nội dung", true);

  save.onclick = () => act(save, "Đang lưu…", async () => {
    await api(path + "message", { message: message.value });
    toast("Đã lưu nội dung.");
    await load();
  }).then(refresh);

  approve.onclick = async () => {
    const ok = await ask("Đăng bài lên Facebook?",
      h("p", {}, `Bài viết và ${d.images.length} ảnh sẽ được đăng công khai lên ${state.options.page} ngay bây giờ.`), "Đăng ngay");
    if (ok) {
      await act(approve, "Đang đăng…", async () => {
        try {
          await api(path + "publish", { revision: d.revision });
          toast("Đã đăng bài lên Facebook.");
        } finally { await load(); }
      });
    }
  };

  const shots = d.images.map((file, i) => h("div", { class: "shot" },
    h("a", { href: imageUrl(d, file), target: "_blank" }, h("img", { src: imageUrl(d, file), alt: "Ảnh " + (i + 1) })),
    canEdit && h("div", { class: "row" },
      h("button", { class: "btn", onclick: async (e) => {
        const button = e.currentTarget;
        if (!await leaveOk()) return;
        const form = await ask("Đổi góc nhìn", h("div", {},
          h("p", { class: "muted" }, "Ảnh mới được thêm vào bài, ảnh cũ vẫn giữ. AI tự dựng phần chưa thấy trong ảnh gốc nên có thể sai khác. Tính phí một ảnh."),
          chips("angle", state.options.angles, "corner")), "Tạo ảnh mới");
        if (form) {
          await act(button, "Đang gửi…", async () => {
            await api(path + "angle", { image: file, angle: form.get("angle") });
            await poll();
          });
        }
      } }, "Đổi góc nhìn"),
      h("button", { class: "btn", onclick: async (e) => {
        const button = e.currentTarget;
        if (!await leaveOk()) return;
        const form = await ask("Đổi màu, vật liệu", h("div", { class: "stack" },
          h("p", { class: "muted" }, "Ảnh mới được thêm vào bài, ảnh cũ vẫn giữ. Tính phí một ảnh."),
          h("label", { class: "field" }, "Phần cần đổi",
            h("select", { name: "item" }, state.options.items.map((i) => h("option", { value: i.id }, i.name)))),
          h("label", { class: "field" }, "Màu hoặc vật liệu mới",
            h("input", { type: "text", name: "change", required: true, maxLength: 200, placeholder: "Ví dụ: da bò màu nâu trầm" }))), "Tạo ảnh mới");
        if (form) {
          await act(button, "Đang gửi…", async () => {
            await api(path + "material", { image: file, item: form.get("item"), change: form.get("change") });
            await poll();
          });
        }
      } }, "Đổi màu, vật liệu"),
      d.images.length > 1 && h("button", { class: "btn danger", "aria-label": "Xóa ảnh " + (i + 1), onclick: async (e) => {
        const button = e.currentTarget;
        if (!await leaveOk()) return;
        if (await ask("Xóa ảnh này?", h("p", {}, "Ảnh bị xóa không khôi phục được."), "Xóa ảnh", true)) {
          await act(button, "Đang xóa…", async () => { await api(path + "remove", { image: file }); await load(); });
        }
      } }, "Xóa"))));

  const remove = canEdit && h("button", { class: "btn danger", onclick: async (e) => {
    const button = e.currentTarget;
    if (await ask("Xóa bài này?", h("p", {}, "Nội dung và toàn bộ ảnh sẽ bị xóa, không khôi phục được."), "Xóa bài", true)) {
      await act(button, "Đang xóa…", async () => {
        await api(path + "delete", {});
        draftView.dirty = null;
        location.hash = "#/review";
      });
    }
  } }, "Xóa bài");

  const reopen = d.status === "publishing" && h("div", { class: "alert" },
    h("p", {}, "Việc đăng bài bị gián đoạn. Hãy mở Page xem bài đã lên chưa trước khi đăng lại."),
    isAdmin() && h("button", { class: "btn", onclick: async (e) => {
      const button = e.currentTarget;
      if (await ask("Đưa về chờ duyệt?", h("p", {}, "Chỉ làm khi bạn chắc chắn bài chưa có trên Page, nếu không bài sẽ bị đăng hai lần."), "Bài chưa có trên Page")) {
        await act(button, "Đang xử lý…", async () => { await api(path + "reopen", {}); await load(); });
      }
    } }, "Đưa về chờ duyệt"));

  return [
    h("div", { class: "head" }, h("span", { class: "tag " + d.status }, STATUS[d.status]),
      h("h1", {}, d.style ? "Bài " + d.style : "Bài viết"),
      h("p", { class: "muted" }, [d.author && "Tạo bởi " + d.author, when(d.name), d.approved_by && d.status === "published" && "Duyệt bởi " + d.approved_by].filter(Boolean).join(" · "))),
    d.warning && h("div", { class: "alert" }, d.warning), reopen,
    h("div", { class: "detail" },
      h("section", {}, h("h2", {}, `${d.images.length} ảnh`), h("div", { class: "shots" }, shots)),
      h("section", { class: "panel stack" }, h("h2", {}, "Nội dung"), message, canEdit && h("div", { class: "row" }, save))),
    open && h("div", { class: "bar" }, hint, h("div", { class: "row" }, remove, isAdmin() && approve)),
    d.post_id && h("p", { class: "head" }, h("a", { href: "https://www.facebook.com/" + d.post_id, target: "_blank", rel: "noopener" }, "Xem bài trên Facebook")),
  ];
}

async function membersView() {
  const roles = { admin: "Quản trị viên", editor: "Người viết bài" };
  const users = await api("users");
  const button = h("button", { class: "btn primary" }, "Lưu tài khoản");
  const form = h("form", { class: "panel stack" },
    h("h2", {}, "Thêm thành viên"),
    h("label", { class: "field" }, "Tên đăng nhập", h("input", { type: "text", name: "name", required: true, maxLength: 30, autocomplete: "off" })),
    h("label", { class: "field" }, "Mật khẩu", h("input", { type: "password", name: "password", required: true, minLength: 8, autocomplete: "new-password" })),
    h("label", { class: "field" }, "Vai trò", h("select", { name: "role" }, h("option", { value: "editor" }, roles.editor), h("option", { value: "admin" }, roles.admin))),
    button, h("p", { class: "muted small" }, "Nhập lại tên đã có để đặt lại mật khẩu và vai trò."));
  form.onsubmit = (e) => {
    e.preventDefault();
    act(button, "Đang lưu…", async () => {
      await api("users", Object.fromEntries(new FormData(form)));
      toast("Đã lưu tài khoản.");
      await render();
    });
  };
  return [head("Thành viên", "Người viết bài tạo và sửa bài của mình. Chỉ quản trị viên được duyệt đăng."),
    h("div", { class: "members" },
      h("div", { class: "panel" }, h("table", {},
        h("thead", {}, h("tr", {}, h("th", {}, "Tên"), h("th", {}, "Vai trò"), h("th", {}))),
        h("tbody", {}, users.map((u) => h("tr", {}, h("td", {}, u.name), h("td", {}, roles[u.role]),
          h("td", {}, u.name !== state.user.name && h("button", { class: "btn danger", onclick: async (e) => {
            const b = e.currentTarget;
            if (await ask(`Xóa tài khoản ${u.name}?`, h("p", {}, "Người này bị đăng xuất ngay. Bài đã tạo vẫn giữ."), "Xóa tài khoản", true)) {
              await act(b, "Đang xóa…", async () => { await api("users/delete", { name: u.name }); await render(); });
            }
          } }, "Xóa"))))))), form)];
}

function renderJobs() {
  const box = $("#jobs");
  if (!box) return;
  box.replaceChildren(...state.jobs.filter((j) => j.status !== "done" && !renderJobs.hidden.has(j.id)).map((j) =>
    h("div", { class: "job " + j.status },
      h("p", {}, j.status === "failed" ? `${j.label} bị lỗi: ${j.error}` : j.label + "…"),
      j.status === "running" ? h("span", { class: "spin" })
        : h("button", { class: "btn", onclick: () => { renderJobs.hidden.add(j.id); renderJobs(); } }, "Đã hiểu"))));
}
renderJobs.hidden = new Set();

async function poll() {
  clearTimeout(state.timer);
  if (!state.user) return;
  const before = new Set(state.jobs.filter((j) => j.status === "running").map((j) => j.id));
  try { state.jobs = await api("jobs"); } catch { if (state.user) state.timer = setTimeout(poll, 5000); return; }
  renderJobs();
  const done = state.jobs.filter((j) => j.status === "done" && before.has(j.id));
  if (done.length) {
    toast(done[0].label + ": đã xong.");
    // Không vẽ lại khi người dùng đang nhập dở.
    if (location.hash.startsWith("#/draft/") && draftView.dirty?.()) toast("Đã xong. Lưu nội dung để thấy ảnh mới.");
    else if (!$("#dialog").open) await load(!onCreatePage());
  }
  if (state.jobs.some((j) => j.status === "running")) state.timer = setTimeout(poll, 2500);
}

async function load(redraw = true) {
  state.drafts = await api("drafts");
  if (redraw) await render(); else renderNav();
}

function renderNav() {
  const waiting = state.drafts.filter((d) => d.status !== "published").length;
  const links = [["#/create", "Tạo bài viết"], ["#/review", "Chờ duyệt", waiting], ["#/published", "Đã đăng"]];
  if (isAdmin()) links.push(["#/members", "Thành viên"]);
  $("#nav").replaceChildren(...links.map(([href, label, count]) =>
    h("a", { href, class: location.hash === href || (href === "#/create" && onCreatePage()) ? "on" : "" }, label, count ? h("span", { class: "count" }, count) : null)));
}

async function render() {
  const route = location.hash;
  let view;
  try {
    draftView.dirty = null;
    view = route.startsWith("#/draft/") ? await draftView(route.slice(8))
      : route === "#/review" ? listView(false) : route === "#/published" ? listView(true)
      : route === "#/members" && isAdmin() ? await membersView() : route === "#/pdf" ? pdfView() : route === "#/reference" ? refView() : createView(false);
  } catch (e) {
    view = [h("div", { class: "panel empty" }, h("p", {}, e.message), h("a", { href: "#/review" }, "Về danh sách chờ duyệt"))];
  }
  if (!state.user || route !== location.hash) return;
  $("#view").replaceChildren(...view.filter(Boolean));
  renderNav();
}

async function start() {
  clearTimeout(state.timer);
  const me = await api("me");
  if (!me.user) { loginView(me.setup); return; }
  state.user = me.user;
  state.options = await api("options");
  if (!location.hash) history.replaceState(null, "", "#/create");
  $("#app").replaceChildren(h("div", { class: "shell" },
    h("aside", { class: "side" },
      h("a", { class: "brand", href: "#/create" }, h("img", { src: "/logo-mark.jpg", alt: "" }),
        h("div", {}, h("b", {}, "KHOIARC"), h("span", {}, "Studio"))),
      h("p", { class: "side-label" }, "Nội dung"),
      h("nav", { id: "nav", style: "display: contents" }),
      h("div", { class: "who" }, h("div", { class: "avatar" }, state.user.name.slice(0, 1).toUpperCase()),
        h("div", { class: "who-name" }, h("b", {}, state.user.name),
          h("span", {}, (isAdmin() ? "Quản trị viên" : "Người viết bài") + " · " + state.options.page)),
        h("button", { onclick: async () => { await api("logout", {}); state.user = state.pdf = state.ref = state.search = null; start(); } }, "Đăng xuất"))),
    h("main", {}, h("div", { id: "jobs", class: "jobs" }), h("div", { id: "view" }))));
  await load();
  await poll();
}

window.onhashchange = () => state.user && load().then(() => window.scrollTo(0, 0), (e) => toast(e.message));
window.onbeforeunload = (e) => { if (draftView.dirty?.()) e.preventDefault(); };
start().catch((e) => toast(e.message));

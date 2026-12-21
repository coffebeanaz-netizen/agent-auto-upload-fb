"use strict";
const $ = (s) => document.querySelector(s);
const state = { user: null, options: null, drafts: [], jobs: [], timer: 0 };
const STATUS = { draft: "Chờ duyệt", publishing: "Cần kiểm tra", published: "Đã đăng", scheduled: "Đã hẹn giờ" };
const isOut = (d) => d.status === "published" || d.status === "scheduled";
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

// Biểu tượng nét mảnh (SVG cố định trong code, không phải dữ liệu người dùng).
const ICONS = {
  user: '<path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm-7 8a7 7 0 0 1 14 0"/>',
  lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
};
function icon(name) {
  const span = h("span", { class: "icon", "aria-hidden": "true" });
  span.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">${ICONS[name]}</svg>`;
  return span;
}

function loginView(setup) {
  const button = h("button", { class: "btn primary wide" }, setup ? "Tạo tài khoản" : "Đăng nhập");
  const password = h("input", { type: "password", name: "password", required: true, minLength: setup ? 8 : 1,
    autocomplete: setup ? "new-password" : "current-password", placeholder: "Mật khẩu" });
  const peek = h("button", { type: "button", class: "peek", "aria-label": "Hiện mật khẩu", onclick: () => {
    const show = password.type === "password";
    password.type = show ? "text" : "password";
    peek.setAttribute("aria-label", show ? "Ẩn mật khẩu" : "Hiện mật khẩu");
    peek.classList.toggle("on", show);
  } }, icon("eye"));
  const form = h("form", { class: "login-form stack" },
    h("div", { class: "login-brand" }, h("img", { src: "/logo-mark.jpg", alt: "" }),
      h("div", {}, h("b", {}, "KHOIARC"), h("span", {}, "Studio"))),
    h("div", {}, h("h1", {}, setup ? "Tạo quản trị viên" : "Chào mừng trở lại"),
      h("p", { class: "muted" }, setup
        ? "Đây là tài khoản đầu tiên, có quyền duyệt bài và thêm thành viên."
        : "Đăng nhập để tiếp tục làm việc cùng KHÓI.")),
    h("label", { class: "field" }, "Tên đăng nhập", h("div", { class: "input-icon" }, icon("user"),
      h("input", { type: "text", name: "name", autocomplete: "username", required: true, maxLength: 30, autofocus: true, placeholder: "ví dụ: kts.an" }))),
    h("label", { class: "field" }, "Mật khẩu", h("div", { class: "input-icon" }, icon("lock"), password, peek)),
    button);
  const side = h("div", { class: "login-side" },
    h("div", { class: "login-card" }, form),
    h("p", { class: "login-foot small" }, `© ${new Date().getFullYear()} KHÓI Architects · Hệ thống nội bộ · Quên mật khẩu? Liên hệ quản trị viên`));
  form.onsubmit = (e) => {
    e.preventDefault();
    act(button, "Đang xử lý…", async () => {
      await api(setup ? "setup" : "login", Object.fromEntries(new FormData(form)));
      await start();
    });
  };
  const hero = h("div", { class: "login-hero", "aria-hidden": "true" },
    h("img", { class: "hero-img", src: "/login-hero.jpg", alt: "" }),
    h("div", { class: "hero-text" },
      h("p", { class: "eyebrow" }, "KHÓI Architecture Studio"),
      h("h2", {}, "Kiến tạo không gian sống, kể câu chuyện của từng ngôi nhà."),
      h("div", { class: "hero-thumbs" }, ["/login-1.jpg", "/login-2.jpg", "/login-3.jpg"].map((src) => h("img", { src, alt: "" })))));
  $("#app").replaceChildren(h("div", { class: "login" }, hero, side));
}

const CREATE_TABS = [["#/create", "Tạo bài và ảnh mới"], ["#/paste", "Dán ảnh & gỡ logo"], ["#/before-after", "Trước – sau"], ["#/series", "Chuỗi bài"], ["#/reference", "Từ bài tham khảo"], ["#/pdf", "Từ ảnh trong PDF"]];
const onCreatePage = () => CREATE_TABS.some(([href]) => href === location.hash);

function createTabs() {
  return h("nav", { class: "tabs", "aria-label": "Cách tạo bài" },
    CREATE_TABS.map(([href, label]) => h("a", { href, class: location.hash === href ? "on" : "" }, label)));
}

function pasteRebrandView() {
  const o = state.options;
  const rb = state.rebrand ||= { id: "", all: [], images: [], remove_old: true, logo_hint: "", write_mode: "ai", message: "", topic: "" };
  const limit = o.max_images || 10;
  const countEl = h("span", { class: "muted small" });
  const uploadNote = h("p", { class: "muted small" });
  const list = h("div", { class: "photo-grid sortable" });
  const button = h("button", { class: "btn primary" }, "Gỡ logo & tạo bài đăng");

  const draw = () => {
    countEl.textContent = `Đã có ${rb.images.length}/${limit} ảnh · số trên ảnh là thứ tự đăng Facebook`;
    button.disabled = !rb.images.length;
    list.replaceChildren(...rb.images.map((f, i) => h("div", { class: "photo on" },
      h("a", { href: `/api/pdfs/${rb.id}/${f}`, target: "_blank", title: "Xem ảnh gốc" },
        h("img", { src: `/api/pdfs/${rb.id}/${f}`, alt: "Ảnh " + (i + 1) })),
      h("span", { class: "check" }, i + 1),
      h("div", { class: "photo-tools" },
        h("button", { type: "button", title: "Sang trái", disabled: i === 0, onclick: () => { [rb.images[i - 1], rb.images[i]] = [rb.images[i], rb.images[i - 1]]; draw(); } }, "←"),
        h("button", { type: "button", title: "Sang phải", disabled: i === rb.images.length - 1, onclick: () => { [rb.images[i + 1], rb.images[i]] = [rb.images[i], rb.images[i + 1]]; draw(); } }, "→"),
        h("button", { type: "button", title: "Bỏ ảnh", onclick: () => { rb.images.splice(i, 1); draw(); } }, "✕")))));
  };

  let busyCount = 0;
  const addFiles = async (files) => {
    const valid = [...files].filter((f) => f && f.type && f.type.startsWith("image/"));
    if (!valid.length) { toast("Không tìm thấy ảnh hợp lệ trong clipboard hoặc file vừa chọn."); return; }
    for (const chosen of valid) {
      if (rb.images.length >= limit) { toast(`Mỗi bài tối đa ${limit} ảnh.`); break; }
      if (chosen.size > 15 * 1024 * 1024) { toast((chosen.name || "Ảnh") + ": lớn hơn 15 MB."); continue; }
      busyCount++;
      uploadNote.textContent = `Đang tiếp nhận ảnh (${busyCount})…`;
      try {
        const blob = /^image\/(jpeg|png)$/.test(chosen.type) ? chosen : new Blob([await chosen.arrayBuffer()], { type: "image/png" });
        const r = await api("refs/image" + (rb.id ? "?id=" + rb.id : ""), blob);
        const added = r.images.filter((f) => !rb.images.includes(f) && !(rb.all || []).includes(f));
        rb.id = r.id;
        rb.all = r.images;
        rb.images.push(...added);
        draw();
      } catch (e) {
        toast((chosen.name || "Ảnh dán") + ": " + e.message);
      } finally {
        busyCount--;
        uploadNote.textContent = busyCount ? `Đang tiếp nhận ảnh (${busyCount})…` : "";
      }
    }
  };

  const fileInput = h("input", { type: "file", accept: "image/jpeg,image/png,image/webp", multiple: true, style: "display:none", onchange: async () => {
    await addFiles([...fileInput.files]);
    fileInput.value = "";
  } });

  const pasteArea = h("div", { class: "paste-box", tabIndex: 0, role: "region", "aria-label": "Khung dán và tải ảnh" },
    h("div", { class: "paste-icon" }, "📋"),
    h("b", {}, "Bấm vào khung này rồi nhấn Ctrl + V để dán lần lượt từng ảnh chụp màn hình"),
    h("p", { class: "muted small" }, "Bạn có thể chụp màn hình (Win + Shift + S / PrtSc) và Ctrl + V liên tiếp nhiều lần như trong khung chat, hoặc kéo thả / tải nhiều ảnh cùng lúc."),
    h("div", { class: "row" },
      h("button", { type: "button", class: "btn", onclick: () => fileInput.click() }, "📁 Chọn nhiều ảnh từ máy")),
    fileInput);

  pasteArea.ondragover = (e) => { e.preventDefault(); pasteArea.classList.add("over"); };
  pasteArea.ondragleave = () => pasteArea.classList.remove("over");
  pasteArea.ondrop = async (e) => { e.preventDefault(); pasteArea.classList.remove("over"); await addFiles([...e.dataTransfer.files]); };

  pasteRebrandView.onPaste = async (e) => {
    if (location.hash !== "#/paste" || $("#dialog").open) return;
    const tag = document.activeElement?.tagName;
    const items = [...(e.clipboardData?.items || [])];
    const imageFiles = items.filter((it) => it.type.startsWith("image/")).map((it) => it.getAsFile()).filter(Boolean);
    if (!imageFiles.length) {
      if (tag !== "INPUT" && tag !== "TEXTAREA") toast("Clipboard chưa có ảnh. Hãy chụp màn hình hoặc sao chép ảnh rồi nhấn Ctrl + V.");
      return;
    }
    e.preventDefault();
    pasteArea.classList.add("flash");
    setTimeout(() => pasteArea.classList.remove("flash"), 350);
    await addFiles(imageFiles);
  };

  const removeOldCheck = h("input", { type: "checkbox", name: "remove_old", checked: rb.remove_old, onchange: () => {
    rb.remove_old = removeOldCheck.checked;
    hintField.hidden = !rb.remove_old;
  } });
  const hintInput = h("input", { type: "text", name: "logo_hint", maxLength: 200, value: rb.logo_hint,
    placeholder: "Không bắt buộc — ví dụ: logo góc dưới, dòng số điện thoại ngang ảnh", oninput: () => { rb.logo_hint = hintInput.value; } });
  const hintField = h("label", { class: "field", hidden: !rb.remove_old }, "Gợi ý vị trí/tên logo cần gỡ (nếu muốn chỉ rõ)", hintInput);

  const aiFields = h("div", { class: "stack", hidden: rb.write_mode !== "ai" },
    h("label", { class: "field" }, "Văn phong AI viết",
      h("select", { name: "style" }, o.styles.map((s) => h("option", { value: s.id }, `${s.name}: ${s.voice_name.toLowerCase()}`)))),
    h("label", { class: "field" }, "Loại ảnh",
      h("select", { name: "kind" }, o.photo_kinds.map((k) => h("option", { value: k.id }, k.name)))),
    h("label", { class: "field" }, "Thông tin công trình / ý chính",
      h("textarea", { name: "topic", rows: 4, maxLength: 1500, value: rb.topic, oninput: (e) => { rb.topic = e.target.value; },
        placeholder: "Ví dụ: biệt thự hiện đại 3 tầng tại Hà Đông, hoàn thiện nội thất gỗ óc chó" })));

  const manualBox = h("textarea", { name: "message", rows: 7, maxLength: 10000, value: rb.message,
    oninput: (e) => { rb.message = e.target.value; },
    placeholder: "Nhập sẵn nội dung bài đăng Facebook của bạn (hệ thống sẽ tự gắn thêm chữ ký & hashtag bộ nhận diện nếu chưa có)…" });
  const manualFields = h("div", { class: "stack", hidden: rb.write_mode !== "manual" },
    h("label", { class: "field" }, "Nội dung bài đăng", manualBox));

  const modeRadios = h("div", { class: "chips" }, [
    ["ai", "AI tự viết bài theo bộ ảnh"],
    ["manual", "Tự nhập nội dung bài"],
  ].map(([val, label]) => h("label", { class: "chip" },
    h("input", { type: "radio", name: "write_mode", value: val, checked: rb.write_mode === val, onchange: () => {
      rb.write_mode = val;
      aiFields.hidden = val !== "ai";
      manualFields.hidden = val !== "manual";
    } }),
    h("span", {}, label))));

  const clearBtn = h("button", { type: "button", class: "btn", onclick: () => {
    rb.id = ""; rb.all = []; rb.images = []; draw();
  } }, "Xóa danh sách ảnh");

  const form = h("form", { class: "create" },
    h("div", { class: "stack" },
      h("section", { class: "panel stack" },
        h("div", { class: "panel-head" }, h("h2", {}, "1. Dán hoặc tải ảnh lên"), countEl),
        pasteArea,
        uploadNote,
        list,
        h("div", { class: "row" }, clearBtn)),
      h("section", { class: "panel stack" },
        h("h2", {}, "2. Gỡ logo / watermark cũ trong ảnh"),
        h("label", { class: "toggle" }, removeOldCheck,
          h("span", {}, "Tự động nhận diện và gỡ sạch logo, chữ chìm, số điện thoại trên ảnh bằng AI")),
        hintField,
        h("p", { class: "muted small" }, "AI chỉ vẽ bù đúng vào vùng có logo/chữ cũ và giữ nguyên 100% độ sắc nét gốc của toàn bộ bức ảnh.")),
    ),
    h("div", { class: "panel stack sticky" },
      h("h2", {}, "3. Nội dung bài đăng"),
      modeRadios,
      aiFields,
      manualFields,
      h("label", { class: "check" }, h("input", { type: "checkbox", name: "owned", required: true, checked: true }),
        "Đây là ảnh của tôi hoặc tôi có quyền sử dụng"),
      button,
      h("p", { class: "muted small" }, "Sau khi xử lý xong, bài và toàn bộ ảnh đã gỡ logo sẽ nằm trong mục Chờ duyệt để bạn kiểm tra lại trước khi đăng lên Facebook.")));

  form.onsubmit = (e) => {
    e.preventDefault();
    act(button, "Đang gửi xử lý…", async () => {
      if (!rb.images.length) throw new Error("Hãy dán (Ctrl+V) hoặc chọn ít nhất 1 ảnh.");
      const data = new FormData(form);
      const isManual = rb.write_mode === "manual";
      if (isManual && !manualBox.value.trim()) throw new Error("Hãy nhập nội dung bài đăng hoặc chuyển sang chế độ AI tự viết bài.");
      await api("rebrand/draft", {
        id: rb.id,
        images: rb.images,
        remove_old: removeOldCheck.checked,
        logo_hint: hintInput.value,
        style: data.get("style") || "modern",
        kind: data.get("kind") || "photo",
        topic: data.get("topic") || "",
        message: isManual ? manualBox.value : "",
        owned: data.has("owned"),
      });
      rb.id = ""; rb.all = []; rb.images = [];
      draw();
      toast("Đã nhận yêu cầu gỡ logo và tạo bài. Xem tiến độ ở thanh phía trên.");
      await poll();
    });
  };

  draw();
  return [head("Dán ảnh & gỡ logo", "Dán liên tiếp nhiều ảnh chụp màn hình (Ctrl+V) hoặc tải ảnh lên — tự động gỡ sạch logo/watermark cũ và tạo bài đăng."), createTabs(), form];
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
      !reference && h("label", { class: "field" }, "Mẫu bài",
        h("select", { name: "template" }, o.templates.map((t) => h("option", { value: t.id }, t.name)))),
      !reference && h("label", { class: "toggle" }, h("input", { type: "checkbox", name: "consistent", checked: true }),
        h("span", {}, "Bộ ảnh nhất quán: các ảnh là cùng một công trình, như chụp trong một buổi")),
      button,
      h("p", { class: "muted small" }, "Mỗi ảnh tính phí Gemini. Bài chỉ được đăng sau khi quản trị viên duyệt.")));
  form.onsubmit = (e) => {
    e.preventDefault();
    act(button, "Đang gửi…", async () => {
      const data = Object.fromEntries(new FormData(form));
      await api("drafts", { ...data, count: Number(data.count), consistent: data.consistent === "on" });
      toast("Đã nhận yêu cầu. Bạn có thể làm việc khác trong lúc chờ.");
      await poll();
    });
  };
  return [head("Tạo bài viết", reference
    ? "Dán một bài có văn phong bạn thích để viết bài mới theo giọng đó."
    : "Chọn phong cách, ảnh và giọng văn sẽ đi cùng nhau."), createTabs(), form];
}

function beforeAfterView() {
  const o = state.options;
  const ba = state.ba ||= { id: "", image: "" };
  const preview = h("div", { class: "ba-preview" });
  const showPreview = () => preview.replaceChildren(ba.image
    ? h("img", { src: `/api/pdfs/${ba.id}/${ba.image}`, alt: "Ảnh hiện trạng" })
    : h("p", { class: "muted" }, "Chưa có ảnh. Chọn ảnh phòng thô, nhà cũ hoặc hiện trạng công trình."));
  showPreview();
  const file = h("input", { type: "file", accept: "image/jpeg,image/png", onchange: async () => {
    const chosen = file.files[0];
    if (!chosen) return;
    file.disabled = true;
    try {
      const data = await api("refs/image", chosen);
      Object.assign(ba, { id: data.id, image: data.images[data.images.length - 1] });
      showPreview();
    } catch (e) { toast(e.message); }
    file.value = ""; file.disabled = false;
  } });
  const button = h("button", { class: "btn primary" }, "Tạo bài trước – sau");
  const form = h("form", { class: "create" },
    h("div", { class: "stack" },
      h("section", { class: "panel stack" }, h("h2", {}, "1. Ảnh hiện trạng"), file, preview),
      h("fieldset", { class: "panel" }, h("legend", {}, "2. Phong cách sau cải tạo"),
        h("div", { class: "styles" }, o.styles.map((s, i) => h("label", { class: "style" },
          h("input", { type: "radio", name: "style", value: s.id, checked: i === 0 }),
          h("span", { class: "swatch" }, s.colors.map((c) => { const part = h("i"); part.style.background = c; return part; })),
          h("div", { class: "name" }, h("b", {}, s.name))))))),
    h("div", { class: "panel stack sticky" },
      h("label", { class: "field" }, "Không gian",
        h("select", { name: "space" }, o.spaces.map((s) => h("option", { value: s.id }, s.name)))),
      h("label", { class: "field" }, "Ghi chú cho bài",
        h("textarea", { name: "topic", rows: 4, maxLength: 1500, placeholder: "Ví dụ: phòng khách nhà phố cũ, thiếu sáng, chủ nhà muốn ấm cúng hơn" })),
      h("label", { class: "toggle" }, h("input", { type: "checkbox", name: "owned" }),
        h("span", {}, "Ảnh này của tôi hoặc khách đã đồng ý cho dùng")),
      button,
      h("p", { class: "muted small" }, "AI giữ nguyên khung phòng và góc chụp, dựng phương án thiết kế mới (tính phí 1 ảnh). Bài gồm ảnh so sánh, ảnh sau và ảnh trước; cuối bài ghi rõ ảnh sau là phối cảnh ý tưởng.")));
  form.onsubmit = (e) => {
    e.preventDefault();
    act(button, "Đang gửi…", async () => {
      if (!ba.image) throw new Error("Hãy chọn ảnh hiện trạng trước.");
      const data = Object.fromEntries(new FormData(form));
      await api("before-after/draft", { id: ba.id, image: ba.image, style: data.style, space: data.space, topic: data.topic, owned: data.owned === "on" });
      toast("Đã nhận yêu cầu. Bạn có thể làm việc khác trong lúc chờ.");
      await poll();
    });
  };
  return [head("Tạo bài viết", "Biến ảnh hiện trạng thành bài trước – sau, kiểu bài được chia sẻ nhiều nhất trong ngành nhà."), createTabs(), form];
}

function seriesView() {
  const o = state.options;
  const button = h("button", { class: "btn primary" }, "Tạo chuỗi bài");
  const form = h("form", { class: "create" },
    h("div", { class: "stack" },
      h("fieldset", { class: "panel" }, h("legend", {}, "Phong cách công trình"),
        h("div", { class: "styles" }, o.styles.map((s, i) => h("label", { class: "style" },
          h("input", { type: "radio", name: "style", value: s.id, checked: i === 0 }),
          h("span", { class: "swatch" }, s.colors.map((c) => { const part = h("i"); part.style.background = c; return part; })),
          h("div", { class: "name" }, h("b", {}, s.name), h("span", { class: "muted small" }, s.voice_name))))))),
    h("div", { class: "panel stack sticky" },
      h("label", { class: "field" }, "Ý tưởng công trình",
        h("textarea", { name: "topic", rows: 5, maxLength: 1500, placeholder: "Ví dụ: nhà phố 3 tầng 5x20 m cho gia đình 4 người, thích nhiều cây xanh" })),
      h("label", { class: "field" }, "Số phần", h("select", { name: "parts" }, [2, 3, 4, 5].map((n) => h("option", { value: n, selected: n === 3 }, n + " bài")))),
      h("label", { class: "field" }, "Ảnh mỗi bài", h("select", { name: "count" }, [2, 3, 4, 5, 6].map((n) => h("option", { value: n, selected: n === 3 }, n + " ảnh")))),
      button,
      h("p", { class: "muted small" }, "AI chia công trình thành các phần (mặt tiền, phòng khách, bếp…), mỗi phần một bài nháp. Ảnh đầu tiên làm mẫu cho tất cả ảnh sau nên các bài trông như cùng một ngôi nhà. Tính phí theo tổng số ảnh. Gợi ý: hẹn giờ đăng cách nhau 1-2 ngày.")));
  form.onsubmit = (e) => {
    e.preventDefault();
    act(button, "Đang gửi…", async () => {
      const data = Object.fromEntries(new FormData(form));
      await api("series", { style: data.style, topic: data.topic, parts: +data.parts, count: +data.count });
      toast("Đã nhận yêu cầu. Chuỗi bài mất vài phút, các bài sẽ vào mục Chờ duyệt.");
      await poll();
    });
  };
  return [head("Tạo bài viết", "Một công trình kể qua nhiều bài liên tiếp, giữ khách theo dõi Page."), createTabs(), form];
}

async function insightsView() {
  const d = await api("insights");
  const button = h("button", { class: "btn primary" }, d.updated ? "Cập nhật số liệu" : "Lấy số liệu lần đầu");
  button.onclick = () => act(button, "Đang phân tích…", async () => { await api("insights/refresh", {}); toast("Đã cập nhật."); await render(); });
  const posts = d.posts || [];
  return [head("Hiệu quả bài viết", "Đọc tương tác 30 bài gần nhất của Page. AI rút bài học và tự áp dụng khi viết bài mới và khi chấm điểm."),
    h("section", { class: "panel stack" },
      h("div", { class: "panel-head" }, h("h2", {}, "Bài học rút ra"), button),
      d.updated ? h("p", { class: "muted small" }, "Cập nhật lúc " + d.updated.replace("T", " ") + (d.best_hours ? " · Giờ đăng hiệu quả: " + d.best_hours : "")) : null,
      d.lessons ? h("ul", { class: "lessons" }, d.lessons.split(";").map((l) => l.trim()).filter(Boolean).map((l) => h("li", {}, l)))
        : h("p", { class: "muted" }, d.updated ? "Chưa đủ bài để rút bài học (cần ít nhất 3 bài)." : "Chưa có số liệu. Bấm nút bên trên để lấy.")),
    posts.length ? h("section", { class: "panel" }, h("h2", {}, "Xếp hạng bài"),
      h("div", { class: "scroll" }, h("table", {},
        h("thead", {}, h("tr", {}, ["#", "Bài viết", "Cảm xúc", "Bình luận", "Chia sẻ", "Điểm"].map((c) => h("th", {}, c)))),
        h("tbody", {}, posts.map((p, i) => h("tr", {},
          h("td", {}, i + 1),
          h("td", {}, h("a", { href: p.link, target: "_blank", rel: "noopener", class: "clip" }, p.message.slice(0, 120) || "(không có chữ)"),
            h("div", { class: "muted small" }, p.created_time.slice(0, 16).replace("T", " "))),
          h("td", {}, p.reactions), h("td", {}, p.comments), h("td", {}, p.shares), h("td", {}, h("b", {}, p.score))))))),
      h("p", { class: "muted small" }, "Điểm = cảm xúc + 3 × bình luận + 5 × chia sẻ.")) : null];
}

function listView(published) {
  const items = state.drafts.filter((d) => isOut(d) === published);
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
          [d.scheduled_at && "Đăng lúc " + d.scheduled_at.replace("T", " "), d.style, d.images.length + " ảnh", d.author, when(d.name)].filter(Boolean).join(" · "))))))];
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
    const pad = (n) => String(n).padStart(2, "0");
    const local = (t) => `${t.getFullYear()}-${pad(t.getMonth() + 1)}-${pad(t.getDate())}T${pad(t.getHours())}:${pad(t.getMinutes())}`;
    const evening = new Date(); evening.setHours(20, 0, 0, 0);
    if (evening - Date.now() < 15 * 60000) evening.setDate(evening.getDate() + 1);
    const ok = await ask("Đăng bài lên Facebook?", h("div", { class: "stack" },
      h("p", {}, `Bài viết và ${d.images.length} ảnh sẽ được đăng công khai lên ${state.options.page}.`),
      h("label", { class: "toggle" }, h("input", { type: "radio", name: "when", value: "now", checked: true }), h("span", {}, "Đăng ngay")),
      h("label", { class: "toggle" }, h("input", { type: "radio", name: "when", value: "later" }), h("span", {}, "Hẹn giờ đăng (Facebook tự đăng, máy tắt vẫn đăng)")),
      h("input", { type: "datetime-local", name: "at", value: local(evening),
        min: local(new Date(Date.now() + 11 * 60000)), max: local(new Date(Date.now() + 29 * 86400000)) }),
      h("p", { class: "muted small" }, "Gợi ý: 11h-13h hoặc 19h-21h là lúc khách hay lướt Facebook.")), "Duyệt");
    if (ok) {
      const scheduled = ok.get("when") === "later" ? ok.get("at") : "";
      await act(approve, "Đang đăng…", async () => {
        try {
          await api(path + "publish", { revision: d.revision, scheduled });
          toast(scheduled ? "Đã hẹn giờ đăng lúc " + scheduled.replace("T", " ") : "Đã đăng bài lên Facebook.");
        } finally { await load(); }
      });
    }
  };

  const reviewBox = h("div", { class: "stack" });
  const reviewBtn = h("button", { class: "btn" }, "Chấm điểm bài");
  reviewBtn.onclick = () => act(reviewBtn, "Đang chấm…", async () => {
    if (dirty()) throw new Error("Lưu nội dung trước khi chấm điểm.");
    const r = await api(path + "review", {});
    const useHook = (hook) => {
      const lines = message.value.split("\n");
      const i = lines.findIndex((l) => l.trim());
      lines[i < 0 ? 0 : i] = hook;
      message.value = lines.join("\n"); refresh(); message.focus();
      toast("Đã thay câu mở đầu. Nhớ bấm Lưu nội dung.");
    };
    reviewBox.replaceChildren(
      h("div", { class: "score " + (r.score >= 80 ? "good" : r.score >= 60 ? "mid" : "low") }, h("b", {}, r.score), h("span", {}, "/100")),
      h("ul", { class: "checks" }, r.checks.map((c) => h("li", { class: c.ok ? "ok" : "bad" }, h("b", {}, (c.ok ? "✓ " : "✗ ") + c.name), c.note && h("span", { class: "muted small" }, " — " + c.note)))),
      r.hooks.length ? h("div", { class: "stack" }, h("b", {}, "3 câu mở đầu gợi ý" + (canEdit ? " (bấm để dùng)" : "")),
        ...r.hooks.map((hook) => canEdit ? h("button", { class: "hook", type: "button", onclick: () => useHook(hook) }, hook) : h("p", { class: "hook" }, hook))) : null,
      r.suggestions.length ? h("div", {}, h("b", {}, "Gợi ý sửa"), h("ul", {}, r.suggestions.map((t) => h("li", {}, t)))) : null);
  });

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
      h("button", { class: "btn", onclick: async (e) => {
        const button = e.currentTarget;
        if (!await leaveOk()) return;
        const first = d.message.split("\n").find((l) => l.trim()) || "";
        const form = await ask("Khung thương hiệu", h("div", { class: "stack" },
          h("p", { class: "muted" }, "Tạo thêm một ảnh dọc 4:5 có logo KHÓI và dòng tiêu đề. Không dùng AI, không tốn phí, ảnh gốc vẫn giữ."),
          h("label", { class: "field" }, "Tiêu đề trên ảnh",
            h("input", { type: "text", name: "title", maxLength: 90, value: first.slice(0, 90) }))), "Tạo ảnh");
        if (form) {
          await act(button, "Đang tạo…", async () => {
            await api(path + "frame", { image: file, title: form.get("title") });
            toast("Đã thêm ảnh có khung."); await load();
          });
        }
      } }, "Khung thương hiệu"),
      h("button", { class: "btn", onclick: async (e) => {
        const button = e.currentTarget;
        if (!await leaveOk()) return;
        const first = d.message.split("\n").find((l) => l.trim()) || "";
        const form = await ask("Ảnh bìa", h("div", { class: "stack" },
          h("p", { class: "muted" }, "Ảnh dọc 4:5 với tiêu đề lớn, tự xếp lên đầu bài để làm ảnh bìa khi lướt. Không tốn phí."),
          h("label", { class: "field" }, "Tiêu đề lớn", h("input", { type: "text", name: "title", required: true, maxLength: 60, value: first.slice(0, 60) })),
          h("label", { class: "field" }, "Dòng phụ (không bắt buộc)", h("input", { type: "text", name: "subtitle", maxLength: 80, placeholder: "Ví dụ: 5 cách bố trí cầu thang và giếng trời" }))), "Tạo ảnh bìa");
        if (form) {
          await act(button, "Đang tạo…", async () => {
            await api(path + "cover", { image: file, title: form.get("title"), subtitle: form.get("subtitle") });
            toast("Đã thêm ảnh bìa lên đầu bài."); await load();
          });
        }
      } }, "Ảnh bìa"),
      h("button", { class: "btn", onclick: async (e) => {
        const button = e.currentTarget;
        if (!await leaveOk()) return;
        const form = await ask("Gỡ logo / watermark cũ", h("div", { class: "stack" },
          h("p", { class: "muted" }, "AI nhận diện và xóa sạch logo, chữ chìm, số điện thoại trên ảnh này, giữ nguyên độ sắc nét gốc."),
          h("label", { class: "field" }, "Gợi ý vị trí logo cần gỡ (không bắt buộc)", h("input", { type: "text", name: "logo_hint", maxLength: 200, placeholder: "Ví dụ: logo ở bậc thang, số điện thoại góc dưới" })),
          h("label", { class: "check" }, h("input", { type: "checkbox", name: "replace", checked: true }), "Ghi đè trực tiếp lên ảnh này (bỏ chọn nếu muốn giữ cả ảnh cũ)")), "Gỡ logo");
        if (form) {
          await act(button, "Đang gửi…", async () => {
            await api(path + "rebrand", {
              image: file,
              logo_hint: form.get("logo_hint") || "",
              replace: form.has("replace"),
            });
            await poll();
          });
        }
      } }, "Gỡ logo"),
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
      h("p", { class: "muted" }, [d.author && "Tạo bởi " + d.author, when(d.name), d.approved_by && isOut(d) && "Duyệt bởi " + d.approved_by, d.scheduled_at && "Hẹn đăng " + d.scheduled_at.replace("T", " ")].filter(Boolean).join(" · "))),
    d.warning && h("div", { class: "alert" }, d.warning), reopen,
    h("div", { class: "detail" },
      h("section", {}, h("h2", {}, `${d.images.length} ảnh`), h("div", { class: "shots" }, shots)),
      h("section", { class: "panel stack" }, h("h2", {}, "Nội dung"),
        d.series && h("p", { class: "muted small" }, `Chuỗi "${d.series.title}" · phần ${d.series.part}/${d.series.total}`),
        message, h("div", { class: "row" }, canEdit && save, reviewBtn), reviewBox)),
    open && h("div", { class: "bar" }, hint, h("div", { class: "row" }, remove, isAdmin() && approve)),
    d.post_id && h("p", { class: "head" }, h("a", { href: "https://www.facebook.com/" + d.post_id, target: "_blank", rel: "noopener" }, "Xem bài trên Facebook")),
    d.images.length && h("p", { class: "head" }, h("a", { class: "btn", href: "#/reels/new/post?draft=" + d.name }, "🎬 Làm video Reels từ bài này")),
    channelsPanel(d, path),
  ];
}


// ---------- Video Reels và chuyển thể ----------
function channelsPanel(d, path) {
  const copy = (text) => h("button", { class: "btn", type: "button", onclick: async () => {
    try { await navigator.clipboard.writeText(text); toast("Đã sao chép."); } catch { toast("Trình duyệt chặn sao chép, hãy bôi đen và sao chép tay."); }
  } }, "Sao chép");
  const make = h("button", { class: d.channels ? "btn" : "btn primary" }, d.channels ? "Chuyển thể lại" : "Chuyển thể sang các kênh");
  make.onclick = () => act(make, "Đang chuyển thể…", async () => { await api(path + "channels", {}); toast("Đã chuyển thể."); await render(); });
  const c = d.channels;
  const block = (label, text) => text && h("details", { class: "channel" }, h("summary", {}, label),
    h("pre", { class: "channel-text" }, text), copy(text));
  const site = c?.website;
  const siteText = site && [site.title, site.meta && "Mô tả: " + site.meta, site.slug && "Đường dẫn: /" + site.slug, "", site.body].filter((x) => x !== undefined && x !== "").join("\n");
  return h("section", { class: "panel stack" },
    h("div", { class: "panel-head" }, h("h2", {}, "Một ý tưởng, nhiều kênh"), make),
    !c && h("p", { class: "muted small" }, "AI viết lại bài này thành chú thích Instagram, kịch bản video ngắn, bài website chuẩn SEO và tin nhắn Zalo cho khách cũ. Dán tay sang từng kênh."),
    c && block("Instagram", c.instagram), c && block("Kịch bản video ngắn (Reels, TikTok)", c.video),
    c && block("Bài website (SEO)", siteText), c && block("Tin nhắn Zalo", c.zalo));
}

async function brandView() {
  const k = await api("brandkit");
  const field = (key, label, attrs = {}, area = false) => h("label", { class: "field" }, label,
    area ? h("textarea", { name: key, rows: attrs.rows || 3, maxLength: attrs.max || 1000, value: k[key], placeholder: attrs.ph || "" })
      : h("input", { type: attrs.type || "text", name: key, maxLength: attrs.max || 100, value: k[key], placeholder: attrs.ph || "" }));
  const save = h("button", { class: "btn primary" }, "Lưu bộ nhận diện");
  const form = h("form", { class: "stack" },
    h("section", { class: "panel stack" }, h("h2", {}, "Giọng văn"),
      h("div", { class: "row" }, field("self_name", "Thương hiệu tự xưng", { max: 40 }), field("customer_name", "Gọi khách là", { max: 40 })),
      field("tone", "Giọng văn", { max: 500, rows: 3 }, true),
      field("preferred_words", "Cụm từ nên dùng (cách nhau bằng dấu phẩy)", { ph: "không gian sống, công năng, ánh sáng tự nhiên" }, true),
      field("banned_words", "Từ cấm (cách nhau bằng dấu phẩy)", {}, true)),
    h("section", { class: "panel stack" }, h("h2", {}, "Gói thiết kế"),
      field("market_price", "Phí thiết kế thường gặp trên thị trường (để so sánh: \"thay vì ... thì chỉ ...\")", { max: 100, ph: "300.000-500.000đ/m²" }),
      field("offer", "Gói thiết kế gồm những gì (mỗi dòng một mục, chỉ ghi điều có thật)", { rows: 5, ph: "Phối cảnh 3D nội thất\nBản vẽ mặt bằng công năng\nBóc tách vật liệu" }, true),
      h("p", { class: "muted small" }, "Các dòng này thành phần ✅ trong bài tiếp cận bằng giá. Để trống thì AI chỉ nói về dịch vụ và điểm hay của thiết kế, không tự hứa hạng mục nào.")),
    h("section", { class: "panel stack" }, h("h2", {}, "Cuối bài và hình ảnh"),
      field("signature", "Chữ ký cuối bài (tự thêm vào mọi bài, hiện ở cảnh kết video)", { max: 600, rows: 4, ph: "📞 Hotline: ...\n📍 Địa chỉ: ...\n🌐 Website: ..." }, true),
      field("hashtags", "Hashtag luôn có (cách nhau bằng dấu cách)", { max: 300 }),
      h("label", { class: "field" }, "Màu nhấn (khung ảnh, ảnh bìa, video)", h("input", { type: "color", name: "accent", value: k.accent }))),
    h("div", { class: "row" }, save));
  form.onsubmit = (e) => {
    e.preventDefault();
    act(save, "Đang lưu…", async () => { await api("brandkit", Object.fromEntries(new FormData(form))); toast("Đã lưu. Các bài tạo từ giờ sẽ theo bộ nhận diện mới."); });
  };
  return [head("Bộ nhận diện thương hiệu", "Khai báo một lần, mọi bài viết, chấm điểm, ảnh và video đều tuân theo."), form];
}


// ---------- Module Video Reels ----------
const REEL_STATUS = { script: "Kịch bản", building: "Đang dựng", ready: "Đã dựng", failed: "Dựng lỗi" };

function voicePicker(voices, current) {
  const select = h("select", { name: "voice" }, Object.entries(voices).map(([k, v]) => h("option", { value: k, selected: k === current }, v)));
  const player = h("audio", { controls: true, preload: "none", class: "voice-sample" });
  const listen = h("button", { class: "btn", type: "button" }, "▶ Nghe thử giọng");
  listen.onclick = () => act(listen, "Đang tải giọng…", async () => {
    player.src = "/api/reels/sample?voice=" + select.value;
    await player.play();
  });
  select.onchange = () => { player.removeAttribute("src"); player.load(); };
  return { select, el: h("div", { class: "stack" }, h("label", { class: "field" }, "Giọng đọc (nữ)", select), h("div", { class: "row" }, listen, player)) };
}

async function musicPicker(current) {
  const music = (await api("music")).music;
  const select = h("select", { name: "music" }, h("option", { value: "" }, "Không nhạc nền"), music.map((m) => h("option", { value: m, selected: m === current }, m)));
  const upload = h("input", { type: "file", accept: ".mp3,.m4a,.aac,.wav", style: "display:none", onchange: async () => {
    const chosen = upload.files[0];
    if (!chosen) return;
    try {
      const r = await api("music?name=" + encodeURIComponent(chosen.name), chosen);
      const before = new Set([...select.options].map((o) => o.value));
      select.replaceChildren(h("option", { value: "" }, "Không nhạc nền"), ...r.music.map((m) => h("option", { value: m }, m)));
      select.value = r.music.find((m) => !before.has(m)) || select.value;
      toast("Đã tải nhạc lên.");
    } catch (e) { toast(e.message); }
    upload.value = "";
  } });
  return { select, el: h("div", { class: "stack" }, h("label", { class: "field" }, "Nhạc nền (tự nhỏ lại dưới giọng đọc)", select),
    h("div", { class: "row" }, h("label", { class: "btn" }, "Tải nhạc lên", upload)),
    h("p", { class: "muted small" }, "Chỉ dùng nhạc có bản quyền hoặc miễn phí bản quyền.")) };
}

const REEL_STEPS = ["Chọn nguồn", "Kịch bản và giọng đọc", "Dựng và đăng"];
const stepper = (current) => h("ol", { class: "stepper" }, REEL_STEPS.map((label, i) =>
  h("li", { class: i + 1 < current ? "done" : i + 1 === current ? "on" : "" }, h("b", {}, i + 1 < current ? "✓" : i + 1), h("span", {}, label))));
const reelTag = (r) => r.reel?.id ? ["published", "Đã đăng Reels"] : r.status === "failed" ? ["publishing", "Dựng lỗi"]
  : r.status === "building" ? ["scheduled", "Đang dựng"] : r.status === "generating" ? ["scheduled", "Đang dựng ảnh"] : r.status === "ready" ? ["ready", "Đã dựng"] : ["", "Kịch bản"];

async function reelsView() {
  const d = await api("reels");
  const filter = state.reelFilter ||= "all";
  const groups = { all: ["Tất cả", () => true], script: ["Kịch bản", (r) => r.status === "script" || r.status === "failed"],
    ready: ["Đã dựng", (r) => r.status === "ready" && !r.reel?.id], published: ["Đã đăng", (r) => !!r.reel?.id] };
  const items = d.reels.filter(groups[filter][1]);
  const tabs = h("div", { class: "tabs" }, Object.entries(groups).map(([k, [label, test]]) =>
    h("a", { href: "#/reels", class: k === filter ? "on" : "", onclick: (e) => { e.preventDefault(); state.reelFilter = k; render(); } },
      `${label} (${d.reels.filter(test).length})`)));
  const cards = items.map((r) => {
    const [cls, label] = reelTag(r);
    return h("a", { class: "reel-card", href: "#/reels/" + r.id },
      h("div", { class: "reel-thumb" }, r.images[0] && h("img", { src: `/api/reels/${r.id}/images/${r.scenes.find((x) => x.image)?.image || r.images[0]}`, alt: "", loading: "lazy" }),
        r.seconds ? h("span", { class: "dur" }, `${Math.round(r.seconds)}s`) : null,
        h("span", { class: "tag " + cls }, label)),
      h("b", {}, r.title),
      h("span", { class: "muted small" }, [`${r.scenes.length} cảnh`, r.kind === "tour" ? "toàn cảnh" : r.draft ? "từ bài viết" : "từ ảnh", r.author].filter(Boolean).join(" · ")));
  });
  return [head("Video Reels", "Video dọc 9:16 có giọng đọc nữ, phụ đề chạy theo lời và tiêu đề từng cảnh."),
    h("div", { class: "reel-start" },
      h("a", { class: "start-card", href: "#/reels/new/post" }, h("span", { class: "icon" }, "📝"),
        h("b", {}, "Tạo từ bài viết"), h("span", { class: "muted small" }, "Dùng nội dung và ảnh của một bài đã có. AI chuyển bài thành kịch bản video.")),
      h("a", { class: "start-card", href: "#/reels/new/photos" }, h("span", { class: "icon" }, "🖼️"),
        h("b", {}, "Tạo từ ảnh có sẵn"), h("span", { class: "muted small" }, "Tải ảnh công trình, phối cảnh của bạn. AI xem ảnh và viết kịch bản.")),
      h("a", { class: "start-card featured", href: "#/reels/new/tour" }, h("span", { class: "icon" }, "🏡"),
        h("b", {}, "Video toàn cảnh"), h("span", { class: "muted small" }, "Từ 1-4 ảnh, AI dựng lộ trình tham quan quanh và trong ngôi nhà, camera chuyển động mượt, giọng đọc dẫn tour."))),
    h("section", { class: "stack" }, h("div", { class: "panel-head" }, h("h2", {}, "Video đã tạo"), tabs),
      cards.length ? h("div", { class: "reel-grid" }, cards)
        : h("div", { class: "panel empty" }, h("p", {}, d.reels.length ? "Không có video ở mục này." : "Chưa có video nào. Chọn một cách tạo ở trên để bắt đầu.")))];
}

function reelSettings(d, sourceNote, buildBody, canGo) {
  const voice = voicePicker(d.voices, "Kore");
  const topic = h("textarea", { rows: 4, maxLength: 1500, placeholder: sourceNote.placeholder });
  const go = h("button", { class: "btn primary big" }, "Viết kịch bản →");
  const settings = { voice, topic, go };
  settings.el = (music) => h("section", { class: "panel stack sticky" }, h("h2", {}, "Cài đặt video"), voice.el, music.el,
    h("label", { class: "field" }, sourceNote.label, topic), go,
    h("p", { class: "muted small" }, "Viết kịch bản tốn một lượt Gemini. Giọng đọc chỉ tạo khi bạn bấm Dựng video ở bước sau."));
  go.onclick = () => act(go, "AI đang xem ảnh và viết kịch bản…", async () => {
    const problem = canGo();
    if (problem) throw new Error(problem);
    const r = await api("reels", { ...buildBody(), topic: topic.value, voice: voice.select.value, music: settings.music.select.value });
    location.hash = "#/reels/" + r.id;
  });
  return settings;
}

async function reelNewView(mode, fromDraft) {
  const d = await api("reels");
  const music = await musicPicker("");
  const header = (title, sub) => [h("p", { class: "back" }, h("a", { href: "#/reels" }, "← Video Reels")), head(title, sub), stepper(1)];
  if (mode === "post") {
    const posts = state.drafts.filter((x) => x.images.length);
    let current = posts.find((x) => x.name === fromDraft) || null;
    let picked = new Set(current ? current.images.slice(0, 10) : []);
    const grid = h("div", { class: "post-pick" });
    const imgs = h("div", { class: "stack" });
    const drawImages = () => {
      if (!current) { imgs.replaceChildren(h("p", { class: "muted" }, "Chọn một bài bên trên.")); return; }
      imgs.replaceChildren(h("div", { class: "panel-head" }, h("h2", {}, `Ảnh đưa vào video (${picked.size}/${Math.min(current.images.length, 10)})`),
        h("span", { class: "muted small" }, "Bấm ảnh để bỏ chọn hoặc chọn lại. Tối đa 10 ảnh.")),
        h("div", { class: "photo-grid" }, current.images.map((f) => h("button", { type: "button", class: "photo" + (picked.has(f) ? " on" : ""), onclick: () => {
          if (picked.has(f)) picked.delete(f); else if (picked.size < 10) picked.add(f); else toast("Tối đa 10 ảnh.");
          drawImages();
        } }, h("img", { src: imageUrl(current, f), alt: "" }), h("span", { class: "check" }, picked.has(f) ? "✓" : "")))));
    };
    const drawPosts = () => grid.replaceChildren(...posts.map((x) => h("button", { type: "button", class: "post-card" + (current === x ? " on" : ""), onclick: () => {
      current = x; picked = new Set(x.images.slice(0, 10)); drawPosts(); drawImages();
    } }, h("img", { src: imageUrl(x, x.images[0]), alt: "", loading: "lazy" }),
      h("div", {}, h("span", { class: "tag " + x.status }, STATUS[x.status]), h("p", { class: "clip2" }, x.message.split("\n").find((l) => l.trim()) || "Bài viết"),
        h("span", { class: "muted small" }, `${x.images.length} ảnh · ${when(x.name)}`)))));
    drawPosts(); drawImages();
    const settings = reelSettings(d, { label: "Muốn video nhấn mạnh điều gì? (không bắt buộc)", placeholder: "Ví dụ: tập trung vào giếng trời và ánh sáng tự nhiên" },
      () => ({ draft: current.name, images: [...picked] }),
      () => !current ? "Hãy chọn một bài viết." : !picked.size ? "Hãy chọn ít nhất một ảnh." : "");
    settings.music = music;
    return [...header("Tạo video từ bài viết", "AI chuyển nội dung bài thành kịch bản theo cảnh, mỗi cảnh một ảnh của bài."),
      h("div", { class: "reel-layout" },
        h("div", { class: "stack" },
          h("section", { class: "panel stack" }, h("h2", {}, "1. Chọn bài viết"),
            posts.length ? grid : h("p", { class: "muted" }, "Chưa có bài nào có ảnh. Hãy tạo bài viết trước.")),
          h("section", { class: "panel stack" }, imgs)),
        settings.el(music))];
  }

  // Từ ảnh có sẵn / video toàn cảnh
  const isTour = mode === "tour";
  const limit = isTour ? 4 : 10;
  const up = state.reelUpload ||= { id: "", images: [] };
  if (up.images.length > limit) up.images = up.images.slice(0, limit);
  const list = h("div", { class: "photo-grid sortable" });
  const owned = h("input", { type: "checkbox" });
  const count = h("span", { class: "muted small" });
  const draw = () => {
    count.textContent = isTour ? `${up.images.length}/4 ảnh · nên có ảnh mặt tiền, thêm ảnh nội thất nếu có` : `${up.images.length}/10 ảnh · ảnh đầu tiên thường là cảnh mở video`;
    list.replaceChildren(...up.images.map((f, i) => h("div", { class: "photo on" },
      h("img", { src: `/api/pdfs/${up.id}/${f}`, alt: "" }), h("span", { class: "check" }, i + 1),
      h("div", { class: "photo-tools" },
        h("button", { type: "button", title: "Sang trái", disabled: i === 0, onclick: () => { [up.images[i - 1], up.images[i]] = [up.images[i], up.images[i - 1]]; draw(); } }, "←"),
        h("button", { type: "button", title: "Sang phải", disabled: i === up.images.length - 1, onclick: () => { [up.images[i + 1], up.images[i]] = [up.images[i], up.images[i + 1]]; draw(); } }, "→"),
        h("button", { type: "button", title: "Bỏ ảnh", onclick: () => { up.images.splice(i, 1); draw(); } }, "✕")))));
  };
  const addFiles = async (files) => {
    for (const chosen of files) {
      if (up.images.length >= limit) { toast(`Tối đa ${limit} ảnh.`); break; }
      if (!/^image\/(jpeg|png)$/.test(chosen.type)) { toast(chosen.name + ": chỉ nhận JPG hoặc PNG."); continue; }
      try {
        const r = await api("refs/image" + (up.id ? "?id=" + up.id : ""), chosen);
        const added = r.images.filter((f) => !up.images.includes(f) && !(up.all || []).includes(f));
        up.id = r.id; up.all = r.images; up.images.push(...added);
        draw();
      } catch (e) { toast(e.message); }
    }
  };
  const file = h("input", { type: "file", accept: "image/jpeg,image/png", multiple: true, style: "display:none", onchange: async () => { await addFiles([...file.files]); file.value = ""; } });
  const drop = h("label", { class: "dropzone" }, file, h("b", {}, "Kéo thả ảnh vào đây hoặc bấm để chọn"), h("span", { class: "muted small" }, `JPG, PNG · tối đa ${limit} ảnh · cạnh ngắn từ 512 px`));
  drop.ondragover = (e) => { e.preventDefault(); drop.classList.add("over"); };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = async (e) => { e.preventDefault(); drop.classList.remove("over"); await addFiles([...e.dataTransfer.files]); };
  draw();
  const shots = h("select", {}, [5, 6, 7, 8, 9].map((n) => h("option", { value: n, selected: n === 8 }, `${n} cảnh`)));
  const settings = reelSettings(d, { label: "Mô tả công trình (nên có)", placeholder: "Ví dụ: nhà phố 3 tầng 5x20 m ở Hà Nội, phong cách hiện đại, nhiều cây xanh. Video giới thiệu phối cảnh cho khách." },
    () => ({ id: up.id, images: up.images, owned: owned.checked, ...(isTour ? { mode: "tour", shots: +shots.value } : {}) }),
    () => !up.images.length ? "Hãy tải ít nhất một ảnh." : !owned.checked ? "Hãy xác nhận quyền sử dụng ảnh." : "");
  settings.music = music;
  const go = settings.go.onclick;
  settings.go.onclick = async () => { await go(); if (location.hash.startsWith("#/reels/2")) state.reelUpload = null; };
  if (isTour) settings.go.textContent = "Lên lộ trình và dựng ảnh →";
  return [...header(isTour ? "Video toàn cảnh ngôi nhà" : "Tạo video từ ảnh có sẵn", isTour
    ? "AI lên lộ trình tham quan (ngoài nhà → lối vào → các phòng → hoàng hôn), dựng ảnh từng cảnh giữ đúng ngôi nhà, rồi dựng video có camera chuyển động và giọng dẫn tour."
    : "Tải ảnh công trình hoặc phối cảnh của bạn. AI xem từng ảnh và viết lời giới thiệu."),
    h("div", { class: "reel-layout" },
      h("div", { class: "stack" },
        isTour && h("section", { class: "panel tour-route" }, ["Toàn cảnh", "Góc chéo", "Lối vào", "Phòng khách", "Bếp", "Cầu thang", "Phòng ngủ", "Hoàng hôn"].map((x, i) => h("span", {}, h("b", {}, i + 1), x))),
        h("section", { class: "panel stack" }, h("h2", {}, isTour ? "1. Ảnh ngôi nhà" : "1. Tải ảnh lên"), drop,
          isTour && h("label", { class: "field" }, "Số cảnh", shots),
          isTour && h("p", { class: "muted small" }, "Mỗi cảnh dựng 1 ảnh bằng Nano Banana (tính phí ảnh), mất khoảng 1-3 phút cho cả video. Phần không thấy trong ảnh gốc (ví dụ phòng ngủ) AI sẽ thiết kế cho đồng bộ, hãy xem lại trước khi đăng."),
          h("div", { class: "panel-head" }, h("h2", {}, "Thứ tự ảnh"), count), list,
          h("label", { class: "toggle" }, owned, h("span", {}, "Ảnh này của tôi hoặc tôi được phép sử dụng")),
          up.images.length ? h("button", { class: "btn", type: "button", onclick: () => { state.reelUpload = null; render(); } }, "Bỏ hết, làm lại") : null)),
      settings.el(music))];
}

async function reelView(id) {
  const [r, lists] = await Promise.all([api("reels/" + id), api("reels")]);
  const mine = isAdmin() || r.author === state.user.name;
  const busy = r.status === "building" || r.status === "generating";
  const isTour = r.kind === "tour";
  if (r.status === "generating") {
    clearTimeout(reelView.timer);
    reelView.timer = setTimeout(() => { if (location.hash === "#/reels/" + id && !$("#dialog").open) render(); }, 4000);
  }
  const title = h("input", { type: "text", maxLength: 100, value: r.title });
  const caption = h("textarea", { rows: 4, maxLength: 2200, value: r.caption || "" });
  const voice = voicePicker(lists.voices, r.voice);
  const music = await musicPicker(r.music);
  let scenes = r.scenes.map((s) => ({ ...s }));
  const list = h("div", { class: "scenes" });
  const words = (t) => t.trim().split(/\s+/).filter(Boolean).length;
  const estimate = h("p", { class: "muted small" });
  const drawScenes = () => {
    const total = scenes.reduce((n, s) => n + Math.max(2, 0.5 + words(s.narration) / 2.8), 0);
    estimate.textContent = `${scenes.length} cảnh · ước khoảng ${Math.round(total)} giây`;
    list.replaceChildren(...scenes.map((s, i) => {
      if (isTour) return tourScene(s, i);
      const img = h("img", { src: `/api/reels/${id}/images/${s.image}`, alt: "" });
      const pick = h("select", { "aria-label": "Ảnh của cảnh", disabled: !mine }, r.images.map((f, k) => h("option", { value: f, selected: f === s.image }, "Ảnh " + (k + 1))));
      pick.onchange = () => { s.image = pick.value; img.src = `/api/reels/${id}/images/${s.image}`; };
      const headline = h("input", { type: "text", maxLength: 60, value: s.headline, readOnly: !mine, placeholder: "Chữ to trên màn hình" });
      headline.oninput = () => { s.headline = headline.value; };
      const narration = h("textarea", { rows: 3, maxLength: 300, value: s.narration, readOnly: !mine, placeholder: "Lời đọc" });
      narration.oninput = () => { s.narration = narration.value; drawScenes.soft(); };
      const move = (k) => h("button", { class: "btn", type: "button", disabled: !mine || i + k < 0 || i + k >= scenes.length, onclick: () => {
        [scenes[i], scenes[i + k]] = [scenes[i + k], scenes[i]]; drawScenes(); } }, k < 0 ? "↑" : "↓");
      return h("article", { class: "scene" },
        h("div", { class: "scene-num" }, String(i + 1).padStart(2, "0")), img,
        h("div", { class: "stack" }, h("div", { class: "row" }, pick, i === 0 && h("span", { class: "pill" }, "Câu móc"), i === scenes.length - 1 && h("span", { class: "pill" }, "Kêu gọi")),
          headline, narration),
        mine && h("div", { class: "scene-tools" }, move(-1), move(1),
          h("button", { class: "btn danger", type: "button", disabled: scenes.length < 2, onclick: () => { scenes.splice(i, 1); drawScenes(); } }, "Xóa")));
    }));
  };
  const tourScene = (s, i) => {
    const img = s.image ? h("img", { src: `/api/reels/${id}/images/${s.image}`, alt: "" })
      : h("div", { class: "shot-empty" }, r.status === "generating" ? "Đang dựng ảnh…" : "Chưa có ảnh");
    const field = (key, attrs) => { const el = h(attrs.rows ? "textarea" : "input", { ...attrs, value: s[key] || "", readOnly: !mine }); el.oninput = () => { s[key] = el.value; if (key === "narration") drawScenes.soft(); }; return el; };
    const motion = h("select", { disabled: !mine, "aria-label": "Chuyển động camera" }, Object.entries(lists.motions).map(([k, v]) => h("option", { value: k, selected: k === s.motion }, "🎥 " + v)));
    motion.onchange = () => { s.motion = motion.value; };
    const engine = h("select", { disabled: !mine, "aria-label": "Cách dựng cảnh" },
      h("option", { value: "motion", selected: s.engine !== "ai" }, "Ảnh + chuyển động"),
      h("option", { value: "ai", selected: s.engine === "ai", disabled: !lists.video_ai }, lists.video_ai ? "Video AI (Veo)" : "Video AI (chưa bật)"));
    engine.onchange = () => { s.engine = engine.value; };
    const regen = mine && h("button", { class: "btn", type: "button", disabled: busy }, s.image ? "↻ Tạo lại ảnh" : "Tạo ảnh");
    if (regen) regen.onclick = () => act(regen, "Đang gửi…", async () => {
      await api(`reels/${id}/save`, payload());
      await api(`reels/${id}/shots`, { scenes: [i] }); toast("Đang dựng lại ảnh cảnh " + (i + 1) + "."); await poll(); await render();
    });
    const move = (k) => h("button", { class: "btn", type: "button", disabled: !mine || i + k < 0 || i + k >= scenes.length, onclick: () => {
      [scenes[i], scenes[i + k]] = [scenes[i + k], scenes[i]]; drawScenes(); } }, k < 0 ? "↑" : "↓");
    return h("article", { class: "scene tour" },
      h("div", { class: "scene-num" }, String(i + 1).padStart(2, "0")),
      h("div", { class: "stack" }, img, regen),
      h("div", { class: "stack" },
        h("div", { class: "row" }, field("space", { type: "text", maxLength: 40, placeholder: "Không gian", className: "space-input" }), motion, engine),
        field("headline", { type: "text", maxLength: 60, placeholder: "Chữ trên màn hình" }),
        field("narration", { rows: 3, maxLength: 300, placeholder: "Lời dẫn tour" }),
        h("details", {}, h("summary", { class: "muted small" }, "Mô tả khung hình cho AI (tiếng Anh) và ảnh gốc tham chiếu"),
          field("view", { rows: 3, maxLength: 800 }),
          h("select", { disabled: !mine, onchange: (e) => { s.ref = e.target.value; } }, (r.refs || []).map((f, k) => h("option", { value: f, selected: f === s.ref }, "Ảnh gốc " + (k + 1)))))),
      mine && h("div", { class: "scene-tools" }, move(-1), move(1),
        h("button", { class: "btn danger", type: "button", disabled: scenes.length < 2, onclick: () => { scenes.splice(i, 1); drawScenes(); } }, "Xóa")));
  };
  drawScenes.soft = () => {
    const total = scenes.reduce((n, s) => n + Math.max(2, 0.5 + words(s.narration) / 2.8), 0);
    estimate.textContent = `${scenes.length} cảnh · ước khoảng ${Math.round(total)} giây`;
  };
  drawScenes();
  const add = h("button", { class: "btn", type: "button", disabled: !mine || scenes.length >= 8 }, "＋ Thêm cảnh");
  add.onclick = () => { scenes.splice(scenes.length - 1, 0, isTour ? { image: "", space: "", headline: "", narration: "", view: "", motion: "push_in", engine: "motion", ref: (r.refs || [])[0] } : { image: r.images[0], headline: "", narration: "" }); drawScenes(); };
  const payload = () => ({ title: title.value, caption: caption.value, voice: voice.select.value, music: music.select.value, scenes });
  const save = h("button", { class: "btn" }, "Lưu kịch bản");
  save.onclick = () => act(save, "Đang lưu…", async () => { await api(`reels/${id}/save`, payload()); toast("Đã lưu."); });
  const build = h("button", { class: "btn primary", disabled: busy }, r.has_video ? "Lưu và dựng lại" : "Lưu và dựng video");
  build.onclick = () => act(build, "Đang gửi…", async () => {
    await api(`reels/${id}/save`, payload());
    await api(`reels/${id}/build`, {});
    toast("Đang đọc giọng và dựng video, thường mất 1-2 phút."); await poll(); await render();
  });
  const del = mine && h("button", { class: "btn danger" }, "Xóa video");
  if (del) del.onclick = async () => {
    if (await ask("Xóa video này?", h("p", {}, "Kịch bản, giọng đọc và video sẽ bị xóa."), "Xóa", true)) {
      await act(del, "Đang xóa…", async () => { await api(`reels/${id}/delete`, {}); location.hash = "#/reels"; });
    }
  };
  const reel = r.reel || {};
  const publish = isAdmin() && r.has_video && !reel.id && reel.status !== "publishing" && h("button", { class: "btn primary" }, "Đăng Reels lên Facebook");
  if (publish) publish.onclick = async () => {
    if (!await ask("Đăng Reels?", h("p", {}, `Video ${Math.round(r.seconds || 0)} giây sẽ đăng công khai lên ${state.options.page}, kèm phần mô tả.`), "Đăng Reels")) return;
    await act(publish, "Đang tải lên…", async () => { await api(`reels/${id}/publish`, {}); toast("Đã đăng Reels."); await render(); });
  };
  const stuck = isAdmin() && reel.status === "publishing" && h("div", { class: "alert" },
    h("p", {}, "Lần đăng trước bị gián đoạn. Mở Page kiểm tra Reels đã lên chưa."),
    h("button", { class: "btn", onclick: async (e) => { const b = e.currentTarget;
      if (await ask("Reels chưa có trên Page?", h("p", {}, "Chỉ xác nhận khi chắc chắn, nếu không sẽ đăng trùng."), "Chưa có, cho đăng lại")) await act(b, "…", async () => { await api(`reels/${id}/reset`, {}); await render(); }); } }, "Reels chưa lên, cho đăng lại"));
  const player = r.has_video && h("section", { class: "panel stack reel-player" }, h("h2", {}, "Video"),
    h("video", { src: `/api/reels/${id}/video?v=${r.video_version}`, controls: true, preload: "metadata", class: "reel" }),
    h("p", { class: "muted small" }, `${Math.round(r.seconds || 0)} giây · dựng lúc ${(r.built || "").replace("T", " ")}`),
    h("div", { class: "row" }, h("a", { class: "btn", href: `/api/reels/${id}/video`, download: `khoi-reels-${id}.mp4` }, "Tải về máy"), publish,
      reel.id && h("span", { class: "tag published" }, "Đã đăng Reels")), stuck);
  return [
    h("p", { class: "back" }, h("a", { href: "#/reels" }, "← Video Reels")),
    stepper(r.has_video ? 3 : 2),
    h("div", { class: "head" }, h("span", { class: "tag " + reelTag(r)[0] }, reelTag(r)[1]),
      h("h1", {}, r.title), h("p", { class: "muted" }, [r.author && "Tạo bởi " + r.author, isTour ? "video toàn cảnh" : r.draft && "từ một bài viết"].filter(Boolean).join(" · "))),
    r.status === "generating" ? h("div", { class: "panel stack" }, h("b", {}, `Đang dựng ảnh các cảnh: ${r.progress?.[0] || 0}/${r.progress?.[1] || scenes.length}`),
      h("div", { class: "progress" }, h("i", { style: `width:${Math.round(100 * (r.progress?.[0] || 0) / Math.max(1, r.progress?.[1] || 1))}%` })),
      h("p", { class: "muted small" }, "Trang tự cập nhật. Bạn có thể sửa lời dẫn sau khi ảnh dựng xong."))
      : busy && h("div", { class: "alert" }, "Video đang được dựng. Trang sẽ cập nhật khi xong."),
    r.status !== "failed" && r.error && h("div", { class: "alert" }, r.error),
    isTour && mine && !busy && scenes.some((x) => !x.image) && h("div", { class: "alert" }, "Có cảnh chưa có ảnh. ",
      h("button", { class: "btn", onclick: (e) => act(e.currentTarget, "Đang gửi…", async () => {
        await api(`reels/${id}/save`, payload());
        await api(`reels/${id}/shots`, { scenes: scenes.map((x, k) => (x.image ? -1 : k)).filter((k) => k >= 0) }); await poll(); await render();
      }) }, "Tạo ảnh còn thiếu")),
    r.status === "failed" && r.error && h("div", { class: "alert" }, "Lần dựng trước lỗi: " + r.error),
    h("div", { class: "reel-layout" },
      h("div", { class: "stack" },
        h("section", { class: "panel stack" }, h("div", { class: "panel-head" }, h("h2", {}, isTour ? "Lộ trình tham quan" : "Kịch bản theo cảnh"), estimate), list, mine && h("div", { class: "row" }, add)),
        h("section", { class: "panel stack" }, h("h2", {}, "Thông tin đăng"), h("label", { class: "field" }, "Tên video", title),
          h("label", { class: "field" }, "Mô tả đăng kèm Reels", caption))),
      h("div", { class: "stack" }, player,
        h("section", { class: "panel stack sticky" }, voice.el, music.el,
          mine && h("div", { class: "row" }, save, build), mine && del,
          h("p", { class: "muted small" }, "Chỉ cảnh có lời mới hoặc đổi giọng mới phải đọc lại (tốn phí Gemini); cảnh không đổi dùng lại giọng cũ.")))),
  ];
}


// ---------- Lịch nội dung ----------
const PILLAR_CLASS = { showcase: "p-show", tips: "p-tips", behind: "p-behind", offer: "p-offer" };
function suggestPanel() {
  const out = h("div", { class: "stack" });
  const go = h("button", { class: "btn" }, "Gợi ý bài từ câu hỏi của khách");
  go.onclick = () => act(go, "Đang đọc tin nhắn khách…", async () => {
    const r = await api("calendar/suggest", {});
    if (!r.topics.length) { out.replaceChildren(h("p", { class: "muted" }, "Chưa có câu hỏi nào của khách trong 14 ngày qua.")); return; }
    out.replaceChildren(...r.topics.map((t) => h("div", { class: "suggest" },
      h("div", {}, h("b", {}, t.title), h("p", { class: "muted small" }, `${t.count} khách hỏi: “${t.question}”`), h("p", { class: "small" }, t.brief)),
      h("button", { class: "btn", onclick: async (e) => {
        const button = e.currentTarget;
        const tomorrow = new Date(Date.now() + 86400000).toISOString().slice(0, 10);
        const form = await ask("Thêm vào lịch", h("label", { class: "field" }, "Ngày đăng", h("input", { type: "date", name: "day", value: tomorrow, required: true })), "Thêm");
        if (form) await act(button, "Đang thêm…", async () => {
          await api("calendar/add", { day: form.get("day"), title: t.title, brief: t.brief, pillar: "tips", style: "modern", space: t.space });
          toast("Đã thêm vào lịch."); await render();
        });
      } }, "Thêm vào lịch"))));
  });
  return h("section", { class: "panel stack" },
    h("div", { class: "panel-head" }, h("h2", {}, "Khách đang hỏi gì?"), go),
    h("p", { class: "muted small" }, "Đọc tin nhắn và bình luận khách gửi agent trong 14 ngày qua, gom câu hỏi giống nhau và gợi ý bài trả lời chung."), out);
}

async function calendarView() {
  const d = await api("calendar");
  const styleName = Object.fromEntries(state.options.styles.map((s) => [s.id, s.name]));
  const spaceName = Object.fromEntries(state.options.spaces.map((s) => [s.id, s.name]));
  const draftOf = Object.fromEntries(state.drafts.map((x) => [x.name, x]));
  const today = new Date().toISOString().slice(0, 10);

  const start = h("input", { type: "date", value: today, min: today });
  const weeks = h("select", {}, [1, 2, 3, 4].map((n) => h("option", { value: n, selected: n === 2 }, n + " tuần")));
  const perWeek = h("select", {}, [2, 3, 4, 5, 7].map((n) => h("option", { value: n, selected: n === 3 }, n + " bài/tuần")));
  const focus = h("input", { type: "text", maxLength: 500, placeholder: "Trọng tâm (không bắt buộc), ví dụ: nhà phố cho gia đình trẻ, ưu đãi cuối năm" });
  const planBtn = h("button", { class: "btn primary" }, "Lên lịch bằng AI");
  planBtn.onclick = () => act(planBtn, "Đang lên lịch…", async () => {
    const r = await api("calendar/plan", { start: start.value, weeks: +weeks.value, per_week: +perWeek.value, focus: focus.value });
    toast(`Đã thêm ${r.added} bài vào lịch.`); await render();
  });
  const planner = h("section", { class: "panel stack" }, h("h2", {}, "Lên kế hoạch"),
    h("p", { class: "muted small" }, "AI chia bài theo 4 nhóm: Công trình 40%, Kiến thức 30%, Hậu trường 20%, Ưu đãi 10%, đổi phong cách và không gian giữa các bài. Mỗi lần lên lịch tốn một lượt Gemini (chữ, không tạo ảnh)."),
    h("div", { class: "row" }, start, weeks, perWeek), focus, h("div", { class: "row" }, planBtn));

  const byWeek = {};
  for (const it of d.items) {
    const day = new Date(it.day + "T00:00");
    const monday = new Date(day); monday.setDate(day.getDate() - ((day.getDay() + 6) % 7));
    (byWeek[monday.toISOString().slice(0, 10)] ||= []).push(it);
  }
  const DAYS = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"];
  const card = (it) => {
    const draft = draftOf[it.draft];
    const day = new Date(it.day + "T00:00");
    const make = h("button", { class: "btn primary" }, "Tạo bài");
    make.onclick = () => act(make, "Đang gửi…", async () => { await api("calendar/draft", { id: it.id, count: 4 }); await poll(); toast("Đang tạo bài, xem tiến độ ở góc trên."); });
    const edit = h("button", { class: "btn" }, "Sửa");
    edit.onclick = async () => {
      const form = await ask("Sửa bài trong lịch", h("div", { class: "stack" },
        h("label", { class: "field" }, "Ngày", h("input", { type: "date", name: "day", value: it.day })),
        h("label", { class: "field" }, "Tiêu đề", h("input", { type: "text", name: "title", maxLength: 200, value: it.title, required: true })),
        h("label", { class: "field" }, "Dặn người viết", h("textarea", { name: "brief", rows: 4, maxLength: 1000, value: it.brief }))), "Lưu");
      if (form) { try { await api("calendar/update", { id: it.id, day: form.get("day"), title: form.get("title"), brief: form.get("brief") }); await render(); } catch (e) { toast(e.message); } }
    };
    const del = isAdmin() && h("button", { class: "btn danger" }, "Xóa");
    if (del) del.onclick = async () => {
      if (await ask("Xóa bài khỏi lịch?", h("p", {}, it.title), "Xóa", true)) { try { await api("calendar/delete", { id: it.id }); await render(); } catch (e) { toast(e.message); } }
    };
    return h("article", { class: "plan " + (PILLAR_CLASS[it.pillar] || "") + (it.day < today ? " past" : "") },
      h("div", { class: "plan-day" }, h("b", {}, DAYS[day.getDay()]), h("span", {}, `${day.getDate()}/${day.getMonth() + 1}`)),
      h("div", { class: "plan-body" },
        h("span", { class: "pill" }, d.pillars[it.pillar] || it.pillar),
        h("h3", {}, it.title),
        it.brief && h("p", { class: "muted small" }, it.brief),
        h("p", { class: "small" }, `${styleName[it.style] || it.style} · ${spaceName[it.space] || it.space}`),
        h("div", { class: "row" },
          draft ? h("a", { class: "btn", href: "#/draft/" + draft.name }, STATUS[draft.status] + " · Mở bài")
            : it.draft ? h("span", { class: "muted small" }, "Bản nháp đã bị xóa") : make,
          !draft && edit, del)));
  };
  const weeksView = Object.keys(byWeek).sort().map((w) => h("section", { class: "stack" },
    h("h2", { class: "week" }, "Tuần từ " + w.split("-").reverse().slice(0, 2).join("/")),
    h("div", { class: "plans" }, byWeek[w].map(card))));
  return [head("Lịch nội dung", "AI lên kế hoạch, bạn bấm \"Tạo bài\" từng ô khi sẵn sàng. Bài tạo xong vào mục Chờ duyệt như thường."),
    planner, suggestPanel(),
    ...(weeksView.length ? weeksView : [h("div", { class: "panel empty" }, h("p", {}, "Lịch đang trống. Bấm \"Lên lịch bằng AI\" để bắt đầu."))])];
}


// ---------- Chăm sóc khách hàng (agent) ----------
const LOG_KIND = { reply: "Trả lời bình luận", private: "Nhắn riêng", message: "Trả lời Messenger",
  handoff: "Chuyển nhân viên", skip: "Bỏ qua", error: "Lỗi", start: "Bắt đầu", settings: "Đổi cài đặt" };
const LEAD_STATUS = { new: "Mới", contacted: "Đã liên hệ", won: "Đã chốt", lost: "Không thành" };

const AGENT_TABS = [["#/agent", "Hoạt động và khách hàng"], ["#/agent-train", "Huấn luyện và kiểm thử agent"]];
const onAgentPage = () => AGENT_TABS.some(([href]) => href === location.hash);
const agentTabs = () => h("nav", { class: "tabs", "aria-label": "Chăm sóc khách hàng" },
  AGENT_TABS.map(([href, label]) => h("a", { href, class: location.hash === href ? "on" : "" }, label)));

async function agentView(train) {
  const d = await api("agent");
  const switches = [["enabled", "Bật agent"], ["public_reply", "Trả lời công khai dưới bình luận"],
    ["private_reply", "Nhắn riêng cho người bình luận"], ["messenger", "Trả lời tin nhắn Messenger"]];
  const toggles = h("div", { class: "toggles" }, switches.map(([key, label]) => h("label", { class: "toggle" + (key === "enabled" ? " main" : "") },
    h("input", { type: "checkbox", checked: d.settings[key], disabled: key !== "enabled" && !d.settings.enabled, onchange: async (e) => {
      const box = e.currentTarget;
      if (key === "enabled" && box.checked && !await ask("Bật agent tự động?",
        h("p", {}, "Agent sẽ tự trả lời bình luận và tin nhắn mới trên Page, không chờ duyệt. Lần kiểm tra đầu chỉ ghi nhận tin cũ, không trả lời."), "Bật agent")) {
        box.checked = false; return;
      }
      try { await api("agent/settings", { [key]: box.checked }); toast("Đã lưu cài đặt."); await render(); }
      catch (err) { box.checked = !box.checked; toast(err.message); }
    } }), h("span", {}, label))));
  const st = d.status;
  const statusBox = h("div", { class: "stack" },
    h("p", { class: "muted small" }, d.settings.enabled
      ? `Đang chạy. Tin nhắn kiểm tra mỗi 10 giây, bình luận mỗi 60 giây. Lần gần nhất: ${st.last_poll ? st.last_poll.replace("T", " ") : "chưa"}.`
      : "Agent đang tắt. Bật để tự động trả lời khách."),
    st.last_error && h("div", { class: "alert" }, "Lỗi gần nhất: " + st.last_error),
    ...st.warnings.map((w) => h("div", { class: "alert" }, w)));

  // Báo Gmail
  const mailTo = h("input", { type: "email", maxLength: 120, placeholder: "email-cua-ban@gmail.com", value: d.settings.notify_email || "" });
  const mailOn = h("input", { type: "checkbox", checked: !!d.settings.email_alerts, onchange: async (e) => {
    const box = e.currentTarget;
    try { await api("agent/settings", { email_alerts: box.checked, notify_email: mailTo.value }); toast("Đã lưu cài đặt."); }
    catch (err) { box.checked = !box.checked; toast(err.message); }
  } });
  const mailSave = h("button", { class: "btn" }, "Lưu email");
  mailSave.onclick = () => act(mailSave, "Đang lưu…", async () => {
    await api("agent/settings", { notify_email: mailTo.value }); toast("Đã lưu email.");
  });
  const mailTest = h("button", { class: "btn" }, "Gửi thử");
  mailTest.onclick = () => act(mailTest, "Đang gửi…", async () => {
    await api("agent/settings", { notify_email: mailTo.value });
    const r = await api("agent/test-email", {}); toast("Đã gửi thư thử tới " + r.to);
  });
  const mailBox = h("div", { class: "stack" },
    h("label", { class: "toggle" }, mailOn, h("span", {}, "Báo Gmail khi có khách mới nhắn tin hoặc để lại số điện thoại")),
    h("div", { class: "row" }, mailTo, mailSave, mailTest),
    !d.email_ready && h("div", { class: "alert" },
      "Chưa cấu hình gửi email. Thêm SMTP_USER (địa chỉ Gmail gửi) và SMTP_APP_PASSWORD (Mật khẩu ứng dụng của Google) vào file .env rồi khởi động lại máy chủ."));

  // Khách tiềm năng
  const leadRows = d.leads.map((l) => h("tr", { class: "lead s-" + l.status },
    h("td", {}, h("b", {}, l.name || "Khách"), h("div", { class: "muted small" }, l.source)),
    h("td", {}, l.need || h("span", { class: "muted" }, "—"), l.last_message && h("div", { class: "muted small clip" }, "“" + l.last_message + "”")),
    h("td", {}, l.phone ? h("a", { href: "tel:" + l.phone }, l.phone) : h("span", { class: "muted" }, "—")),
    h("td", { class: "small" }, l.last_seen.replace("T", " ").slice(0, 16)),
    h("td", {}, h("select", { "aria-label": "Trạng thái", class: "lead-status s-" + l.status, onchange: async (e) => {
      const box = e.currentTarget, old = l.status;
      box.className = "lead-status s-" + box.value;
      try { await api("agent/lead", { id: l.id, status: box.value }); l.status = box.value; box.closest("tr").className = "lead s-" + box.value; toast("Đã cập nhật."); }
      catch (err) { box.value = old; box.className = "lead-status s-" + old; toast(err.message); }
    } }, Object.entries(LEAD_STATUS).map(([k, v]) => h("option", { value: k, selected: l.status === k }, v))))));
  const counts = Object.fromEntries(Object.keys(LEAD_STATUS).map((k) => [k, d.leads.filter((l) => l.status === k).length]));
  const leadsPanel = h("section", { class: "panel" },
    h("div", { class: "panel-head" }, h("h2", {}, `Khách tiềm năng (${d.leads.length})`),
      h("div", { class: "row" }, Object.entries(LEAD_STATUS).map(([k, v]) => h("span", { class: "pill s-" + k }, `${v}: ${counts[k]}`)))),
    d.leads.length ? h("div", { class: "scroll" }, h("table", {},
      h("thead", {}, h("tr", {}, ["Khách", "Nhu cầu", "Điện thoại", "Lần cuối", "Trạng thái"].map((c) => h("th", {}, c)))),
      h("tbody", {}, leadRows)))
      : h("p", { class: "muted" }, "Chưa có khách. Khi khách bình luận hoặc nhắn tin, agent sẽ ghi lại ở đây."));

  // Hỏi thử
  const q = h("textarea", { rows: 3, maxLength: 2000, placeholder: "Ví dụ: Thiết kế nhà phố 4x15 m bao nhiêu tiền vậy shop?" });
  const mode = h("select", {}, h("option", { value: "chat" }, "Như tin nhắn Messenger"), h("option", { value: "comment" }, "Như bình luận dưới bài"));
  const out = h("div", { class: "stack" });
  const askBtn = h("button", { class: "btn primary" }, "Hỏi thử");
  askBtn.onclick = () => act(askBtn, "Đang soạn…", async () => {
    const r = await api("agent/ask", { text: q.value, mode: mode.value });
    out.replaceChildren(
      h("p", { class: "small muted" }, `Loại: ${r.intent || "?"}${r.handoff ? " · cần chuyển nhân viên" : ""} · Nguồn: ${r.sources.join(", ") || "không có"}`),
      r.reply && h("div", { class: "bubble" }, h("b", {}, mode.value === "comment" ? "Trả lời công khai" : "Trả lời"), h("p", {}, r.reply)),
      r.private_message && h("div", { class: "bubble" }, h("b", {}, "Tin nhắn riêng"), h("p", {}, r.private_message)));
  });
  const testPanel = h("section", { class: "panel stack" }, h("h2", {}, "Hỏi thử agent"),
    h("p", { class: "muted small" }, "Xem agent sẽ trả lời thế nào. Không gửi gì lên Facebook. Tính phí Gemini mỗi lần hỏi."),
    q, h("div", { class: "row" }, mode, askBtn), out);

  // Kho kiến thức
  const file = h("input", { type: "file", accept: ".txt,.md,.pdf,.docx", onchange: async () => {
    const chosen = file.files[0];
    if (!chosen) return;
    file.disabled = true;
    try { await api("knowledge?name=" + encodeURIComponent(chosen.name), chosen); toast("Đã thêm " + chosen.name); await render(); }
    catch (e) { toast(e.message); file.disabled = false; }
  } });
  const noteName = h("input", { type: "text", maxLength: 80, placeholder: "Tên ghi chú, ví dụ: FAQ" });
  const noteText = h("textarea", { rows: 6, maxLength: 30000, placeholder: "Câu hỏi thường gặp, gói dịch vụ, quy trình làm việc, thời gian thiết kế…" });
  const noteBtn = h("button", { class: "btn" }, "Lưu ghi chú");
  noteBtn.onclick = () => act(noteBtn, "Đang lưu…", async () => {
    await api("knowledge/text", { name: noteName.value, text: noteText.value });
    toast("Đã lưu vào kho kiến thức."); await render();
  });
  const reBtn = h("button", { class: "btn" }, "Đọc lại kho");
  reBtn.onclick = () => act(reBtn, "Đang đọc…", async () => { await api("agent/reindex", {}); toast("Đã cập nhật kho."); await render(); });
  const total = Object.values(d.sources).reduce((a, b) => a + b, 0);
  const kbPanel = h("section", { class: "panel stack" }, h("h2", {}, "Kho kiến thức"),
    h("p", { class: "muted small" }, `${total} đoạn từ ${Object.keys(d.sources).length} nguồn: thông tin thương hiệu, bài đã đăng trên Page và tài liệu bên dưới.`),
    h("ul", { class: "files" }, d.files.map((f) => h("li", {}, h("span", {}, f), h("button", { class: "btn danger", onclick: async (e) => {
      const b = e.currentTarget;
      if (await ask("Xóa tài liệu?", h("p", {}, f), "Xóa", true)) await act(b, "…", async () => { await api("knowledge/delete", { name: f }); await render(); });
    } }, "Xóa")))),
    h("label", { class: "field" }, "Tải tài liệu lên (.txt, .md, .pdf, .docx)", file),
    h("div", { class: "stack note" }, h("b", {}, "Hoặc viết nhanh một ghi chú"), noteName, noteText, h("div", { class: "row" }, noteBtn, reBtn)));

  // Nhật ký
  const logPanel = h("section", { class: "panel" }, h("h2", {}, "Nhật ký hoạt động"),
    d.log.length ? h("ul", { class: "log" }, d.log.map((e) => h("li", {},
      h("div", { class: "row" }, h("span", { class: "tag log-" + e.kind }, LOG_KIND[e.kind] || e.kind),
        h("span", { class: "muted small" }, e.time.replace("T", " ")), e.user && h("b", { class: "small" }, e.user),
        e.post && h("a", { href: e.post, target: "_blank", rel: "noopener noreferrer", class: "small" }, "Bài viết")),
      e.text && h("p", { class: "small" }, "Khách: " + e.text),
      e.answer && h("p", { class: "small answer" }, "Agent: " + e.answer),
      (e.reason || e.error || e.note) && h("p", { class: "small muted" }, e.reason || e.error || e.note))))
      : h("p", { class: "muted" }, "Chưa có hoạt động."));

  if (train) {
    return [head("Chăm sóc khách hàng", "Dạy agent bằng tài liệu của KHÓI, rồi hỏi thử để xem agent trả lời thế nào trước khi bật."),
      agentTabs(), h("div", { class: "agent-grid train" }, kbPanel, testPanel)];
  }
  return [head("Chăm sóc khách hàng", "Agent tự đọc bình luận và tin nhắn của Page, tư vấn bằng kho kiến thức và ghi lại khách tiềm năng."),
    agentTabs(), h("section", { class: "panel stack" }, toggles, statusBox, mailBox),
    h("div", { class: "agent-grid wide" }, leadsPanel, logPanel)];
}

const STAFF_STATUS = { active: "Đang làm", locked: "Tạm khóa", left: "Đã nghỉ" };
const ROLES = { admin: "Quản trị viên", editor: "Người viết bài" };

async function membersView() {
  const users = await api("users");
  const form = h("form", { class: "panel stack sticky" });
  const fill = (u) => {
    const editing = !!u;
    u = u || { name: "", role: "editor", status: "active", full_name: "", phone: "", email: "", position: "", joined_on: "" };
    const input = (label, name, props = {}) => h("label", { class: "field" }, label,
      h("input", { type: "text", name, value: u[name] || "", maxLength: 120, ...props }));
    const button = h("button", { class: "btn primary" }, editing ? "Lưu thay đổi" : "Thêm nhân viên");
    form.replaceChildren(
      h("div", { class: "panel-head" }, h("h2", {}, editing ? "Sửa: " + (u.full_name || u.name) : "Thêm nhân viên"),
        editing && h("button", { type: "button", class: "btn", onclick: () => fill(null) }, "Thêm mới")),
      input("Tên đăng nhập", "name", { required: true, maxLength: 30, autocomplete: "off", readOnly: editing }),
      input("Họ tên", "full_name"),
      h("div", { class: "two" }, input("Điện thoại", "phone", { type: "tel" }), input("Email", "email", { type: "email" })),
      h("div", { class: "two" }, input("Chức vụ", "position", { placeholder: "Kiến trúc sư, Sale…" }),
        input("Ngày vào làm", "joined_on", { type: "date" })),
      h("div", { class: "two" },
        h("label", { class: "field" }, "Vai trò", h("select", { name: "role" },
          Object.entries(ROLES).map(([k, v]) => h("option", { value: k, selected: u.role === k }, v)))),
        h("label", { class: "field" }, "Trạng thái", h("select", { name: "status" },
          Object.entries(STAFF_STATUS).map(([k, v]) => h("option", { value: k, selected: u.status === k }, v))))),
      h("label", { class: "field" }, editing ? "Mật khẩu mới (để trống nếu không đổi)" : "Mật khẩu",
        h("input", { type: "password", name: "password", required: !editing, minLength: 8, autocomplete: "new-password" })),
      button,
      h("p", { class: "muted small" }, "Tạm khóa hoặc Đã nghỉ: nhân viên bị đăng xuất ngay và không đăng nhập được. Bài đã tạo vẫn giữ."));
    form.onsubmit = (e) => {
      e.preventDefault();
      act(button, "Đang lưu…", async () => {
        await api("users", Object.fromEntries(new FormData(form)));
        toast(editing ? "Đã lưu thay đổi." : "Đã thêm nhân viên.");
        await render();
      });
    };
    if (editing) form.scrollIntoView({ behavior: "smooth", block: "nearest" });
  };
  fill(null);

  const history = async (u) => {
    const rows = await api("users/history?name=" + encodeURIComponent(u.name));
    await ask("Lịch sử đăng nhập: " + (u.full_name || u.name), rows.length
      ? h("div", { class: "scroll history" }, h("table", {},
          h("thead", {}, h("tr", {}, h("th", {}, "Thời gian"), h("th", {}, "IP"), h("th", {}, "Kết quả"))),
          h("tbody", {}, rows.map((r) => h("tr", {}, h("td", {}, r.at), h("td", {}, r.ip),
            h("td", {}, h("span", { class: "pill " + (r.success ? "s-won" : "s-lost") }, r.success ? "Thành công" : "Thất bại")))))))
      : h("p", { class: "muted" }, "Chưa có lần đăng nhập nào."), "Đóng");
  };

  const counts = Object.fromEntries(Object.keys(STAFF_STATUS).map((k) => [k, users.filter((u) => u.status === k).length]));
  const table = h("section", { class: "panel" },
    h("div", { class: "panel-head" }, h("h2", {}, `Nhân viên (${users.length})`),
      h("div", { class: "row" }, Object.entries(STAFF_STATUS).map(([k, v]) => h("span", { class: "pill st-" + k }, `${v}: ${counts[k]}`)))),
    h("div", { class: "scroll" }, h("table", { class: "staff" },
      h("thead", {}, h("tr", {}, ["Nhân viên", "Liên hệ", "Trạng thái", "Đăng nhập gần nhất", "Công việc", ""].map((c) => h("th", {}, c)))),
      h("tbody", {}, users.map((u) => h("tr", { class: "st-" + u.status },
        h("td", {}, h("div", { class: "who-cell" }, h("span", { class: "avatar sm" }, (u.full_name || u.name).slice(0, 1).toUpperCase()),
          h("div", {}, h("b", {}, u.full_name || u.name),
            h("div", { class: "muted small" }, [u.name, u.position, ROLES[u.role]].filter(Boolean).join(" · "))))),
        h("td", { class: "small" }, u.phone && h("div", {}, h("a", { href: "tel:" + u.phone }, u.phone)),
          u.email && h("div", {}, h("a", { href: "mailto:" + u.email }, u.email)), !u.phone && !u.email && h("span", { class: "muted" }, "—")),
        h("td", {}, h("span", { class: "pill st-" + u.status }, STAFF_STATUS[u.status]),
          u.joined_on && h("div", { class: "muted small" }, "Vào làm " + u.joined_on.split("-").reverse().join("/"))),
        h("td", { class: "small" }, u.last_login_at ? [h("div", {}, u.last_login_at.slice(0, 16)), h("div", { class: "muted" }, u.last_login_ip)]
          : h("span", { class: "muted" }, "Chưa đăng nhập")),
        h("td", { class: "small stats" }, h("span", { title: "Bài đã tạo" }, `${u.stats.created} tạo`),
          h("span", { title: "Bài của người này đã lên Page" }, `${u.stats.published} đăng`),
          u.role === "admin" && h("span", { title: "Bài đã duyệt đăng" }, `${u.stats.approved} duyệt`)),
        h("td", {}, h("div", { class: "row nowrap" },
          h("button", { class: "btn sm", onclick: () => fill(u) }, "Sửa"),
          h("button", { class: "btn sm", onclick: () => history(u) }, "Lịch sử"),
          u.name !== state.user.name && h("button", { class: "btn sm danger", onclick: async (e) => {
            const b = e.currentTarget;
            if (await ask(`Xóa hẳn tài khoản ${u.name}?`, h("p", {}, "Nên dùng trạng thái \"Đã nghỉ\" để giữ lịch sử. Xóa hẳn thì không khôi phục được; bài đã tạo vẫn giữ."), "Xóa hẳn", true)) {
              await act(b, "…", async () => { await api("users/delete", { name: u.name }); await render(); });
            }
          } }, "Xóa")))))))));
  return [head("Thành viên", "Hồ sơ nhân viên, trạng thái làm việc, lịch sử đăng nhập và thống kê công việc. Chỉ quản trị viên được duyệt đăng."),
    h("div", { class: "members" }, table, form)];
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
  const waiting = state.drafts.filter((d) => !isOut(d)).length;
  const links = [["#/create", "Tạo bài viết"], ["#/reels", "Video Reels"], ["#/calendar", "Lịch nội dung"], ["#/review", "Chờ duyệt", waiting], ["#/published", "Đã đăng"]];
  if (isAdmin()) links.push(["#/insights", "Hiệu quả bài viết"], ["#/brand", "Bộ nhận diện"]);
  if (isAdmin()) links.push(["#/agent", "Chăm sóc khách hàng"], ["#/members", "Thành viên"]);
  $("#nav").replaceChildren(...links.map(([href, label, count]) =>
    h("a", { href, class: location.hash === href || (href === "#/create" && onCreatePage()) || (href === "#/agent" && onAgentPage()) || (href === "#/reels" && location.hash.startsWith("#/reels")) ? "on" : "" }, label, count ? h("span", { class: "count" }, count) : null)));
}

async function render() {
  const route = location.hash;
  let view;
  try {
    draftView.dirty = null;
    view = route.startsWith("#/draft/") ? await draftView(route.slice(8))
      : route === "#/reels/new" ? (location.hash = "#/reels", [])
      : route.startsWith("#/reels/new/") ? await reelNewView(route.startsWith("#/reels/new/post") ? "post" : route.startsWith("#/reels/new/tour") ? "tour" : "photos", new URLSearchParams(route.split("?")[1] || "").get("draft") || "")
      : route.startsWith("#/reels/") ? await reelView(route.slice(8))
      : route === "#/reels" ? await reelsView()
      : route === "#/review" ? listView(false) : route === "#/published" ? listView(true)
      : route === "#/calendar" ? await calendarView() : route === "#/members" && isAdmin() ? await membersView() : onAgentPage() && isAdmin() ? await agentView(route === "#/agent-train") : route === "#/paste" ? pasteRebrandView() : route === "#/before-after" ? beforeAfterView() : route === "#/series" ? seriesView() : route === "#/insights" && isAdmin() ? await insightsView() : route === "#/brand" && isAdmin() ? await brandView() : route === "#/pdf" ? pdfView() : route === "#/reference" ? refView() : createView(false);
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
        h("div", { class: "who-name" }, h("b", {}, state.user.full_name || state.user.name),
          h("span", {}, (isAdmin() ? "Quản trị viên" : "Người viết bài") + " · " + state.options.page)),
        h("button", { onclick: async () => { await api("logout", {}); state.user = state.pdf = state.ref = state.search = state.ba = state.rebrand = null; start(); } }, "Đăng xuất"))),
    h("main", {}, h("div", { id: "jobs", class: "jobs" }), h("div", { id: "view" }))));
  await load();
  await poll();
}

window.addEventListener("paste", (e) => pasteRebrandView.onPaste?.(e));
window.onhashchange = () => state.user && load().then(() => window.scrollTo(0, 0), (e) => toast(e.message));
window.onbeforeunload = (e) => { if (draftView.dirty?.()) e.preventDefault(); };
start().catch((e) => toast(e.message));

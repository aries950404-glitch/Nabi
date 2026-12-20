(() => {
    "use strict";
    const node = (tag, text, className) => {
        const element = document.createElement(tag);
        if (text !== undefined) element.textContent = text;
        if (className) element.className = className;
        return element;
    };
    const link = (text, href, className = "button") => {
        const element = node("a", text, className);
        element.href = href;
        return element;
    };
    const date = value => value ? value.replaceAll("-", "/") : "尚未設定";
    function roomCard(room) {
        const card = node("article", undefined, "card journal-card");
        const title = node("h2");
        title.append(link(`🦷 ${room.name}`, room.detail_url, ""));
        card.append(title, node("p", `⏳ 預計矯正時間：${room.code}`), node("p", `📅 開始日期：${date(room.start_date)}`));
        const progress = node("div", undefined, "journal-panel");
        progress.append(node("h3", "🌷 我的微笑進度"), node("p", `已經努力了 ${room.days_worn} 天`), node("p", `療程進度 ${room.progress}%`));
        const track = node("div", undefined, "journal-progress");
        const bar = node("div", undefined, "home-progress-fill");
        bar.style.width = `${Math.max(0, Math.min(100, Number(room.progress) || 0))}%`;
        track.append(bar);
        progress.append(track, node("p", "每一天的努力，都值得被記錄 ♡"));
        const visit = node("div", undefined, "journal-panel");
        visit.append(node("h3", "📅 下次回診提醒"));
        if (!room.next_visit_date) {
            visit.append(node("p", "還沒有設定下次回診日期呢 🌷"));
        } else {
            visit.append(node("p", `預約日期：${date(room.next_visit_date)}`));
            const days = room.days_until_visit;
            if (days === 0) visit.append(node("h3", "今天回診！💜"), node("p", "祝你今天回診順利 ♡"));
            else if (days > 0) visit.append(node("h3", `距離下次回診還有 ${days} 天`), node("p", days <= 3 ? "回診快到囉！記得確認預約時間 ♡" : "慢慢期待下一次的微笑進步吧 ♡"));
            else visit.append(node("h3", "已過回診日期"), node("p", "記得更新下次回診日期 ♡"));
        }
        visit.append(link(room.next_visit_date ? "✏️ 修改回診日期" : "＋ 設定回診日期", room.next_visit_edit_url));
        card.append(progress, visit);
        if (room.notes) card.append(node("p", `📝 備註：${room.notes}`, "user-text"));
        card.append(link("查看完整牙套日誌 ♡", room.detail_url));
        return card;
    }
    function entryCard(entry) {
        const card = node("article", undefined, "entry");
        card.append(node("div", `📅 ${date(entry.date)}`, "entry-date"));
        for (const [label, value] of [["🦷 調整內容：", entry.adjustment], ["💜 牙齒狀況：", entry.condition], ["📝 備註：", entry.notes]]) {
            if (!value) continue;
            const paragraph = node("p", undefined, "user-text");
            paragraph.append(node("strong", label), document.createTextNode(value));
            card.append(paragraph);
        }
        if (entry.photo_url) {
            const image = node("img");
            image.src = entry.photo_url;
            image.alt = "回診進度照片";
            image.loading = "lazy";
            image.style.cssText = "max-width:100%;max-height:320px;object-fit:contain;border-radius:12px;margin:12px 0";
            card.append(image);
        }
        const actions = node("div", undefined, "entry-actions");
        actions.append(link("✏️ 編輯紀錄", entry.edit_url, "edit-button"), link("🗑️ 刪除紀錄", entry.delete_url, "delete-button"));
        card.append(actions);
        return card;
    }
    class PaginatedList {
        constructor(root) {
            this.root = root;
            this.items = root.querySelector("[data-items]");
            this.status = root.querySelector("[data-status]");
            this.summary = root.querySelector("[data-summary]");
            this.nav = root.querySelector("[data-pagination]");
            this.sequence = 0;
            window.addEventListener("popstate", () => this.load(this.urlPage(), "restore"));
            this.load(this.urlPage(), "restore");
        }
        urlPage() {
            const values = new URL(location.href).searchParams.getAll("page");
            return values.length === 1 ? values[0] : "1";
        }
        renderNavigation(data) {
            this.nav.replaceChildren();
            if (data.total_pages <= 1) return;
            const addButton = (label, target, disabled, current = false) => {
                const button = node("button", label);
                button.type = "button";
                button.disabled = disabled;
                if (current) button.setAttribute("aria-current", "page");
                button.addEventListener("click", () => this.load(target, "push"));
                this.nav.append(button);
            };
            addButton("上一頁", data.page - 1, !data.has_previous);
            const pages = [...new Set([1, data.page - 1, data.page, data.page + 1, data.total_pages])]
                .filter(page => page >= 1 && page <= data.total_pages).sort((a, b) => a - b);
            let previous = 0;
            for (const page of pages) {
                if (previous && page - previous > 1) this.nav.append(node("span", "…"));
                addButton(String(page), page, page === data.page, page === data.page);
                previous = page;
            }
            addButton("下一頁", data.page + 1, !data.has_next);
        }
        async load(page, mode = "push") {
            const sequence = ++this.sequence;
            if (this.controller) this.controller.abort();
            this.controller = new AbortController();
            this.root.setAttribute("aria-busy", "true");
            this.status.textContent = "載入中…";
            try {
                const url = new URL(this.root.dataset.endpoint, location.origin);
                url.searchParams.set("page", page);
                const response = await fetch(url, {
                    headers: {Accept: "application/json"}, credentials: "same-origin",
                    signal: this.controller.signal,
                });
                if (sequence !== this.sequence) return;
                const data = await response.json();
                if (sequence !== this.sequence) return;
                if (!response.ok) {
                    const error = new Error(data.error?.message || "無法載入資料，請稍後再試。");
                    if (response.status === 401) error.loginUrl = data.login_url;
                    throw error;
                }
                this.items.replaceChildren(...data.results.map(this.root.dataset.kind === "rooms" ? roomCard : entryCard));
                if (!data.results.length) this.items.append(node("div", this.root.dataset.kind === "rooms" ? "還沒有牙套日誌呢！建立第一筆紀錄，開始你的微笑旅程吧 ♡" : "🦷 還沒有回診紀錄呢！記錄第一次回診，開始收藏每一段微笑旅程吧 ♡", "empty"));
                this.summary.textContent = `共 ${data.total_count} 筆，第 ${data.page}／${data.total_pages} 頁`;
                const total = document.getElementById(this.root.dataset.totalTarget);
                if (total) total.textContent = `${data.total_count} 筆`;
                this.renderNavigation(data);
                const next = new URL(location.href);
                const values = next.searchParams.getAll("page");
                const normalized = values.length !== 1 || values[0] !== String(data.page);
                next.searchParams.set("page", data.page);
                if (mode === "push" && String(page) === String(data.page) && String(next) !== location.href) {
                    history.pushState(null, "", next);
                } else if (normalized) {
                    history.replaceState(null, "", next);
                }
                this.status.textContent = "載入完成";
            } catch (error) {
                if (sequence !== this.sequence || error.name === "AbortError") return;
                this.status.textContent = mode === "restore"
                    ? "尚未載入網址指定的頁面。請檢查連線後重試。 "
                    : "無法載入資料，請檢查連線後重試。 ";
                if (error.loginUrl) {
                    this.status.textContent = `${error.message} `;
                    this.status.append(link("前往登入", error.loginUrl, ""));
                } else {
                    const retry = node("button", "重試");
                    retry.type = "button";
                    retry.addEventListener("click", () => this.load(page, mode));
                    this.status.append(retry);
                }
            } finally {
                if (sequence === this.sequence) this.root.setAttribute("aria-busy", "false");
            }
        }
    }
    document.querySelectorAll("[data-paginated-list]").forEach(root => new PaginatedList(root));
})();

const messages = [
    "你的笑容，值得每一天的努力。💜",
    "慢慢來沒關係，你正在成為更喜歡的自己。🌷",
    "今天的你，也值得被溫柔對待。♡",
    "每一點小小的進步，都值得被看見。✨",
    "不用急著變得完美，你已經很好了。",
    "加油，拆牙套可以去做牙齒美白。🦷",
    "今天也要記得，為努力的自己感到驕傲。",
    "你的價值，從來不取決於笑容是否完美。💜",
    "有些改變很慢，但不代表它沒有發生。",
    "今天也要好好刷牙",
    "每一次回診，都是你認真照顧自己的證明。",
    "你不需要和別人比較，每個人都有自己的步調。",
    "不想戴五年就記得把時數戴滿。",
    "勇敢不是不害怕，而是願意繼續往前走。♡",
    "你的笑容本來就很美，矯正只是另一段旅程。",
    "有時候，光是好好度過今天就很了不起了。",
    "牙套是最值得的投資。🌷",
    "未來的你，一定會感謝現在照顧自己的你。",
    "別忘了，除了牙齒，你的心情也值得被照顧。",
    "今天也請對鏡子裡的自己微笑一下吧！🦷",
    "每個人都有自己的花期，不必急著盛開。",
    "你已經走過好多努力的日子了，真的很棒。",
    "改變不一定要很快，只要是自己的步伐就好。",
    "吃完巧克力就快把牙套戴起來。",
    "不用成為誰眼中的完美，你可以只是你自己。",
    "那些看似微不足道的堅持，正在悄悄累積。",
    "樂洛伊也有矯正牙齒。",
    "請相信自己，你比想像中更有力量。💜",
    "笑容不只是牙齒整齊，更是自在地喜歡自己。",
    "Trust your journey. Your smile is growing with you. ♡"
];

const today = new Date();

const dayOfYear = Math.floor(
    (
        Date.UTC(
            today.getFullYear(),
            today.getMonth(),
            today.getDate()
        )
        -
        Date.UTC(today.getFullYear(), 0, 1)
    ) / 86400000
);

const index = dayOfYear % messages.length;

const messageElement =
    document.getElementById("daily-message");

if (messageElement) {
    messageElement.textContent = messages[index];
}

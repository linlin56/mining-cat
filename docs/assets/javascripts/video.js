// The presentation video of the home page (docs/index.md).
// The page shows a picture that links to YouTube: nothing is loaded from YouTube until the picture is clicked.
// Then the picture gives way to the player, from youtube-nocookie.com, which plays the video.
document.addEventListener("click", (event) => {
  const link = event.target.closest("a.mc-video[data-youtube]");
  if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return;
  event.preventDefault();
  const player = document.createElement("iframe");
  player.src = `https://www.youtube-nocookie.com/embed/${link.dataset.youtube}?autoplay=1&rel=0`;
  player.title = "Introducing MiningCat";
  player.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
  player.allowFullscreen = true;
  player.className = "mc-video";
  link.replaceWith(player);
});

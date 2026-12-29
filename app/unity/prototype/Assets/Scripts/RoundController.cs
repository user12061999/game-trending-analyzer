using UnityEngine;

namespace RadarPrototype
{
    public sealed class RoundController : MonoBehaviour
    {
        [SerializeField] private PrototypeConfig[] configs;
        private TrialLog log;
        private int variant;
        private int level = 1;
        private int selected = -1;
        private int pressed = -1;
        private float started;
        private bool recording;
        private string feedback;
        private PrototypeConfig Config => configs[variant];
        public Board Current { get; private set; }
        public string LogPath => log.FilePath;

        public void Configure(PrototypeConfig[] settings) => configs = settings;

        private void OnEnable()
        {
            log = new TrialLog();
            Restart(0, 1);
        }

        private void OnDisable() => Finish();
        private void OnApplicationQuit() => Finish();

        public void Restart(int nextVariant, int nextLevel)
        {
            Finish();
            variant = nextVariant;
            level = nextLevel;
            Current = Config.CreateBoard(level);
            selected = pressed = -1;
            feedback = null;
        }

        private void Finish()
        {
            if (!recording) return;
            recording = false;
            log.Record(Config, level, Current, Time.realtimeSinceStartup - started);
        }

        public bool Act(int from, int to, bool tool = false)
        {
            if (Current.Finished) return false;
            if (!(tool ? Current.UseTool() : Current.TryMove(from, to)))
            {
                feedback = "Chưa khớp. Hãy thử một ô khác.";
                return false;
            }
            if (!recording)
            {
                started = Time.realtimeSinceStartup;
                recording = true;
            }
            feedback = null;
            selected = -1;
            if (Current.Finished) Finish();
            return true;
        }

        private void OnGUI()
        {
            if (Current == null) return;
            var previous = GUI.matrix;
            bool wide = Screen.width >= Screen.height * 1.35f;
            float w = wide ? 1000 : 600, h = wide ? 650 : 968;
            float scale = Mathf.Min(Screen.width / w, Screen.height / h);
            if (scale <= 0) return;
            GUI.matrix = Matrix4x4.TRS(new Vector3((Screen.width - w * scale) / 2, (Screen.height - h * scale) / 2),
                Quaternion.identity, new Vector3(scale, scale, 1));
            try
            {
                DrawPanel(wide);
                DrawGrid(wide ? 420 : 20, wide ? 44 : 342);
            }
            finally { GUI.matrix = previous; }
        }

        private void DrawPanel(bool wide)
        {
            float width = wide ? 350 : 544, y = wide ? 54 : 18;
            Text(new Rect(28, y, width, 28), "RADAR   /   " + Config.Trial.mechanic.ToUpperInvariant() +
                 (Config.Trial.planVersion == 0 ? "   ·   NHÁP" : "   ·   V" + Config.Trial.planVersion), 16, Mint, true);
            Text(new Rect(28, y + 32, width, 58), Current.Title, 42, Color.white, true);
            Text(new Rect(28, y + 92, width, wide ? 94 : 68), Current.Guide, 21, Muted, true);
            y += wide ? 212 : 168;
            float slot = width / configs.Length;
            for (int i = 0; i < configs.Length; i++)
            {
                if (Button(new Rect(28 + i * slot, y, slot - 6, 52), configs[i].Label, variant == i, wide ? 16 : 20) && i != variant)
                    Restart(i, level);
            }
            y += 62;
            if (Config.Trial.levels > 1)
            {
                for (int i = 1; i <= Config.Trial.levels; i++)
                    if (Button(new Rect(28 + (i - 1) * width / 3, y, width / 3 - 6, 44), "Màn " + i, level == i, 18) && i != level)
                        Restart(variant, i);
                y += 54;
            }
            if (wide) y += 20;
            string count = Current.ScoreLabel + "   " + Current.Score;
            if (Current is MergeBoard merge) count += "      /      Mục tiêu   " + merge.Target;
            else count += "      /      Lượt   " + Current.Turns;
            Text(new Rect(28, y, width, 36), count, 21, Color.white, true);
            if (wide)
            {
                Text(new Rect(28, y + 50, width, 72), Config.Trial.metric, 18, Muted, true);
                Text(new Rect(28, 575, width, 50), "CSV   /   Playtests", 16, Muted, true);
            }
        }

        private void DrawGrid(float x, float y)
        {
            var sort = Current as ParcelSlots;
            var tiles = Current as TileGrid;
            var e = Event.current;
            var mouse = e.mousePosition;
            float step = sort != null ? Mathf.Min(124, 520f / Current.Width) : 444f / Current.Width;
            float left = x + 280 - Current.Width * step / 2;
            float top = y + (sort == null ? 8 : 72);
            int hover = -1;
            Box(new Rect(x, y - 8, 560, 478), Shell);
            if (sort != null)
            {
                for (int col = 0; col < sort.Width; col++)
                    Text(new Rect(left + col * step, y + 10, step, 48), Letter(col + 1), 24, Palette[col]);
                Text(new Rect(x, y + 322, 560, 32), "Ô TẠM", 17, Muted);
            }
            for (int i = 0; i < Current.Count; i++)
            {
                Rect r = new Rect(left + i % Current.Width * step, top + i / Current.Width * step, step, step);
                if (sort != null && i >= sort.MainCount)
                    r = new Rect(x + 280 - 50 * (sort.Count - sort.MainCount) + (i - sort.MainCount) * 100, y + 355, 100, 100);
                if (r.Contains(mouse)) hover = i;
                int value = Current.Value(i);
                bool picked = selected == i || pressed == i;
                if (picked) Box(r, Gold);
                var fill = value == 0 ? Empty : tiles != null ? Mint : Palette[sort != null ? value - 1 : (int)Mathf.Log(value, 2)];
                Box(Inset(r, 5), fill);
                if (value > 0 && tiles == null)
                    Text(r, sort != null ? Letter(value) : value.ToString(), 34, Ink);
            }
            var tray = new Rect(x, y + 490, 354, 64);
            if (tiles != null)
            {
                var preview = new Rect(x, tray.y, 90, 64);
                Box(preview, Shell);
                if (preview.Contains(mouse)) hover = Board.Tray;
                tray.xMin += 102;
                foreach (var p in tiles.Piece)
                {
                    Box(new Rect(x + 18 + p.x * 18, tray.y + 5 + p.y * 18, 16, 16), Gold, 3);
                    if (hover >= 0 && !tiles.Finished && hover % 6 + p.x < 6 && hover / 6 + p.y < 6)
                    {
                        var ghost = new Rect(left + (hover % 6 + p.x) * step, top + (hover / 6 + p.y) * step, step, step);
                        Box(Inset(ghost, 10), tiles.Fits(hover) ? Gold : Palette[2]);
                    }
                }
            }
            else if (sort == null && tray.Contains(mouse)) hover = Board.Tray;
            if (!Current.Finished) HandlePointer(e, hover, tiles != null);
            if (Current.Finished)
            {
                Box(new Rect(x + 32, y + 165, 496, 134), Ink);
                Text(new Rect(x + 32, y + 176, 496, 54), tiles == null ? "Hoàn thành!" : "Hết nước đi", 32, Mint);
                Text(new Rect(x + 32, y + 230, 496, 46), Current.ScoreLabel + "   " + Current.Score, 23, Color.white);
            }
            if (Current.ToolReady && !Current.Finished)
            {
                if (Button(tray, Current.ToolLabel, true, 21)) Act(0, 0, true);
            }
            else Text(tray, Current.Finished ? "Đã kết thúc" : Current.ToolLabel, 21, Muted);
            if (Button(new Rect(x + 366, y + 490, 194, 64), "Chơi lại", Current.Finished, 21)) Restart(variant, level);
            Text(new Rect(x, y + 558, 560, 48), log.Error ?? feedback ?? (Current.Finished ? "Đã lưu CSV trong Playtests" : ""), 17, Gold);
        }

        private void HandlePointer(Event e, int hover, bool tiles)
        {
            if (e.button != 0) return;
            if (e.type == EventType.MouseDown && hover != -1 && !(hover == Board.Tray && !tiles))
            {
                pressed = hover;
                e.Use();
            }
            else if (e.type == EventType.MouseUp && pressed != -1)
            {
                int from = pressed;
                pressed = -1;
                if (hover != -1)
                {
                    if (tiles && hover >= 0) Act(from, hover);
                    else if (!tiles && from != hover) Act(from, hover);
                    else if (!tiles && selected == hover) selected = -1;
                    else if (!tiles && selected >= 0) Act(selected, hover);
                    else if (Current.CanSelect(hover)) selected = hover;
                }
                e.Use();
            }
        }

        private static readonly Color Ink = new Color32(13, 25, 41, 255);
        private static readonly Color Shell = new Color32(23, 42, 63, 255);
        private static readonly Color Empty = new Color32(43, 65, 88, 255);
        private static readonly Color Muted = new Color32(184, 206, 221, 255);
        private static readonly Color Mint = new Color32(99, 230, 194, 255);
        private static readonly Color Gold = new Color32(255, 209, 103, 255);
        private static readonly Color[] Palette = { new Color32(120, 208, 255, 255), Mint,
            new Color32(255, 141, 134, 255), new Color32(192, 162, 255, 255), Gold, Color.white };
        private static string Letter(int n) => ((char)('A' + n - 1)).ToString();
        private static Rect Inset(Rect r, float v) => new Rect(r.x + v, r.y + v, r.width - 2 * v, r.height - 2 * v);
        private static void Box(Rect r, Color color, float radius = 12) =>
            GUI.DrawTexture(r, Texture2D.whiteTexture, ScaleMode.StretchToFill, true, 0, color, 0, radius);

        private GUIStyle label;
        private void Text(Rect r, string text, int size, Color color, bool left = false)
        {
            if (label == null) label = new GUIStyle(GUI.skin.label) { richText = false, wordWrap = true };
            label.normal.textColor = color;
            label.fontSize = size;
            label.fontStyle = size >= 20 ? FontStyle.Bold : FontStyle.Normal;
            label.alignment = left ? TextAnchor.MiddleLeft : TextAnchor.MiddleCenter;
            GUI.Label(r, text, label);
        }

        private bool Button(Rect r, string title, bool active, int size)
        {
            Box(r, active ? Mint : (r.Contains(Event.current.mousePosition) ? Empty : Shell));
            Text(r, title, size, active ? Ink : Color.white);
            return GUI.Button(r, GUIContent.none, GUIStyle.none);
        }
    }
}

// Copy to Assets/Editor in a disposable export, then run -batchmode -executeMethod RadarSmoke.Start.
using System;
using System.IO;
using System.Linq;
using RadarPrototype;
using RadarPrototype.Editor;
using UnityEditor;
using UnityEngine;

[InitializeOnLoad]
public static class RadarSmoke
{
    private const string Key = "RadarSmoke.Pending";
    private static int ticks;
    private static bool error;

    static RadarSmoke()
    {
        EditorApplication.update += Check;
        Application.logMessageReceived += (message, stack, type) =>
        {
            if (type == LogType.Exception || type == LogType.Error || type == LogType.Assert) error = true;
        };
    }

    public static void Start()
    {
        PrototypeSetup.Open();
        PrototypeSetup.Open(); // A repeated open must preserve the existing scene and settings.
        SessionState.SetBool(Key, true);
        EditorApplication.EnterPlaymode();
    }

    private static void Require(bool ok, string message)
    {
        if (!ok) throw new InvalidOperationException(message);
    }

    private static void Check()
    {
        if (!SessionState.GetBool(Key, false) || !EditorApplication.isPlaying || ++ticks < 12) return;
        SessionState.SetBool(Key, false);
        try
        {
            var game = UnityEngine.Object.FindObjectOfType<RoundController>();
            Require(game != null && game.Current != null && !error, "Broken scene or Play Mode exception");
            var spec = JsonUtility.FromJson<Trial>(File.ReadAllText("Assets/Trial.json"));
            int runs = 0;
            for (int variant = 0; variant < spec.variants.Length; variant++)
            for (int level = 1; level <= spec.levels; level++)
            {
                game.Restart(variant, level);
                Board b = game.Current;
                Require(!b.Finished && b.Score == 0 && !game.Act(-1, -5), "Initial state");
                if (b is MergeBoard merge)
                {
                    Require(b.Width == variant + 4 && !game.Act(0, Board.Tray), "Merge variant");
                    int far = Enumerable.Range(6, b.Count - 6).First(i => b.Value(i) != 0);
                    Require(!game.Act(0, 0) && !game.Act(0, far), "Invalid merge");
                    SolveMerge(game, merge);
                }
                else if (b is ParcelSlots sort)
                {
                    Require(sort.Count - sort.MainCount == variant + 1 && !game.Act(0, 1), "Sort variant");
                    SolveSort(game, sort);
                }
                else
                {
                    var tile = (TileGrid)b;
                    Require(!game.Act(0, 5) && game.Act(0, 0) && !game.Act(0, 0), "Placement bounds or overlap");
                    Require(game.Act(0, 0, true) && game.Act(0, 0, true) == (variant == 0), "Rotation budget");
                    for (int step = 0; step < 500 && !b.Finished; ++step)
                    {
                        int i = Array.FindIndex(Enumerable.Range(0, 36).ToArray(), tile.Fits);
                        Require(i < 0 ? game.Act(0, 0, true) : game.Act(0, i), "Grid move");
                    }
                }
                Require(b.Finished && !game.Act(0, 1) && !game.Act(0, 0, true), "Terminal lock");
                string[] lines = File.ReadAllLines(game.LogPath);
                Require(lines.Length == ++runs + 1 && lines.Last().Contains(",complete,"), "Completed run count");
                Require(lines.Last().Split(',')[8] == b.Score.ToString(), "KPI");
            }
            game.Restart(0, 1);
            Require(game.Act(0, game.Current is ParcelSlots s ? s.MainCount : game.Current is TileGrid ? 0 : 1), "Retry");
            game.Restart(0, 1);
            var csv = File.ReadAllLines(game.LogPath);
            Require(csv.Length == runs + 2 && csv.Last().Contains(",aborted,") && game.Current.Score == 0, "Abort on retry");
            Require(!error, "Unity logged errors");
            Debug.Log($"RADAR_PASS {spec.mechanic} runs={runs} aborted=1 csv={game.LogPath}");
            EditorApplication.Exit(0);
        }
        catch (Exception ex)
        {
            Debug.LogError("RADAR_FAIL " + ex);
            EditorApplication.Exit(1);
        }
    }

    private static void SolveMerge(RoundController game, MergeBoard b)
    {
        Require(game.Act(0, 1) && b.Value(1) == 2 && b.Value(0) == 0, "Merge conservation");
        var all = Enumerable.Range(0, b.Count).ToArray();
        for (int steps = 0; steps < 32 && !b.ToolReady; ++steps)
        {
            int n = all.Where(i => b.Value(i) > 0).Min(i => b.Value(i));
            int[] pair = all.Where(i => b.Value(i) == n).Take(2).ToArray();
            int a = pair[0], c = pair[1];
            if (c == 0 || c == 1) { int tmp = a; a = c; c = tmp; }
            int target = a == 1 ? 1 : 0;
            int other = 1 - target;
            if (a != target)
            {
                if (b.Value(target) > 0) Require(game.Act(target, all.First(i => b.Value(i) == 0)), "Clear first");
                Require(game.Act(a, target), "Move first");
            }
            if (c != other)
            {
                if (b.Value(other) > 0) Require(game.Act(other, all.First(i => b.Value(i) == 0)), "Clear second");
                Require(game.Act(c, other), "Move second");
            }
            Require(game.Act(0, 1), "Join");
        }
        Require(game.Act(0, 0, true) && b.Score == b.Turns, "Delivery");
    }

    private static void SolveSort(RoundController game, ParcelSlots b)
    {
        Require(game.Act(0, b.MainCount) && game.Act(0, 0, true) && b.Score == 1 && b.Value(0) == 2, "Undo");
        var all = Enumerable.Range(0, b.Count).ToArray();
        for (int step = 0; step < 32 && !b.Finished; ++step)
        {
            int hole = Array.FindIndex(all, i => b.Value(i) == 0);
            int source = all.First(i => b.Value(i) > 0 && (i >= b.MainCount || b.Value(i) != i % b.Width + 1)
                                        && (hole >= b.MainCount || b.Value(i) == hole % b.Width + 1));
            Require(game.Act(source, hole), "Sort");
        }
    }
}

using System;
using System.Globalization;
using System.IO;
using System.Text;
using UnityEngine;

namespace RadarPrototype
{
    public sealed class TrialLog
    {
        private const string Header = "run_id,idea_id,plan_version,mechanic,variant,level,status,turns,value,seconds";
        public string FilePath { get; }
        public string Error { get; private set; }

        public TrialLog()
        {
            string root = Application.isEditor ? Directory.GetParent(Application.dataPath).FullName : Application.persistentDataPath;
            FilePath = Path.Combine(root, "Playtests", $"runs-{DateTime.UtcNow:yyyyMMdd-HHmmss}-{Guid.NewGuid():N}.csv");
        }

        public void Record(PrototypeConfig config, int level, Board board, float elapsed)
        {
            string state = board.Finished ? "complete" : "aborted";
            var trial = config.Trial;
            string entry = string.Join(",", Guid.NewGuid().ToString("N"), trial.ideaId, trial.planVersion,
                trial.mechanic, config.Code, level, state, board.Turns, board.Score,
                elapsed.ToString("F2", CultureInfo.InvariantCulture));
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(FilePath));
                string header = File.Exists(FilePath) ? "" : Header + "\n";
                File.AppendAllText(FilePath, header + entry + "\n", new UTF8Encoding(false));
                Debug.Log("Radar CSV · " + FilePath);
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException)
            {
                Error = "Không ghi được CSV. Kiểm tra quyền ghi thư mục Playtests.";
                Debug.LogWarning(Error + " " + ex.Message);
            }
        }
    }
}

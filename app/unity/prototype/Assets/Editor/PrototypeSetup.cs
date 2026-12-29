using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace RadarPrototype.Editor
{
    public static class PrototypeSetup
    {
        public const string ScenePath = "Assets/Playtest/Prototype.unity";

        [InitializeOnLoadMethod]
        private static void OnLoad()
        {
            if (!Application.isBatchMode) EditorApplication.delayCall += FirstOpen;
        }

        private static void FirstOpen()
        {
            if (EditorApplication.isCompiling || EditorApplication.isUpdating)
            {
                EditorApplication.delayCall += FirstOpen;
                return;
            }
            if (EditorApplication.isPlayingOrWillChangePlaymode || Directory.Exists("Assets/Playtest")) return;
            if (SceneManager.sceneCount == 1 && !SceneManager.GetActiveScene().isDirty &&
                string.IsNullOrEmpty(SceneManager.GetActiveScene().path)) Open();
        }

        [MenuItem("Tools/Radar/Open Prototype")]
        public static void Open()
        {
            if (EditorApplication.isPlayingOrWillChangePlaymode) return;
            if (!Application.isBatchMode && !EditorSceneManager.SaveCurrentModifiedScenesIfUserWantsTo()) return;
            if (File.Exists(ScenePath))
            {
                EditorSceneManager.OpenScene(ScenePath);
                return;
            }
            if (Directory.Exists("Assets/Playtest"))
                throw new IOException("Assets/Playtest đã có dữ liệu. Hãy giải nén bản mới vào thư mục riêng.");
            var spec = JsonUtility.FromJson<Trial>(File.ReadAllText("Assets/Trial.json"));
            AssetDatabase.CreateFolder("Assets", "Playtest");
            var configs = new PrototypeConfig[spec.variants.Length];
            for (int i = 0; i < configs.Length; i++)
            {
                var config = ScriptableObject.CreateInstance<PrototypeConfig>();
                config.Configure(spec, i);
                AssetDatabase.CreateAsset(config, "Assets/Playtest/Config-" + config.Code + ".asset");
                configs[i] = config;
            }
            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            var camera = new GameObject("Main Camera").AddComponent<Camera>();
            camera.clearFlags = CameraClearFlags.SolidColor;
            camera.backgroundColor = new Color32(13, 25, 41, 255);
            camera.orthographic = true;
            var root = new GameObject("Prototype");
            root.AddComponent<RoundController>().Configure(configs);
            var prefab = PrefabUtility.SaveAsPrefabAssetAndConnect(root, "Assets/Playtest/Prototype.prefab", InteractionMode.AutomatedAction);
            if (!prefab || !EditorSceneManager.SaveScene(scene, ScenePath)) throw new IOException("Không tạo được prototype.");
            if (EditorBuildSettings.scenes.Length == 0)
                EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
            AssetDatabase.SaveAssets();
        }
    }
}

using System;
using System.Collections.ObjectModel;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using Windows.Storage;
using Lumaleum.Models;

namespace Lumaleum.Services
{
    public sealed class HistoryStore
    {
        private const int MaxEntries = 200;
        private const string FileName = "history.json";
        private static HistoryStore _current;

        public static HistoryStore Current
        {
            get
            {
                if (_current == null)
                {
                    _current = new HistoryStore();
                    _current.Load();
                }
                return _current;
            }
        }

        public ObservableCollection<HistoryItem> Entries { get; } = new ObservableCollection<HistoryItem>();

        public void Add(string url, string title)
        {
            var existing = Entries.FirstOrDefault(e => e.Url == url);
            if (existing != null)
            {
                Entries.Remove(existing);
            }
            Entries.Insert(0, new HistoryItem
            {
                Url = url,
                Title = title ?? url,
                VisitedAt = DateTime.Now,
            });
            while (Entries.Count > MaxEntries)
            {
                Entries.RemoveAt(Entries.Count - 1);
            }
        }

        public void Remove(HistoryItem item)
        {
            Entries.Remove(item);
        }

        public void Clear()
        {
            Entries.Clear();
        }

        public void Save()
        {
            SaveAsync().DoNotWait();
        }

        private async Task SaveAsync()
        {
            try
            {
                var folder = ApplicationData.Current.LocalFolder;
                var file = await folder.CreateFileAsync(FileName, CreationCollisionOption.ReplaceExisting);
                var json = Serialize();
                await FileIO.WriteTextAsync(file, json);
            }
            catch
            {
            }
        }

        private void Load()
        {
            LoadAsync().DoNotWait();
        }

        private async Task LoadAsync()
        {
            try
            {
                var folder = ApplicationData.Current.LocalFolder;
                var file = await folder.GetFileAsync(FileName);
                var json = await FileIO.ReadTextAsync(file);
                Deserialize(json);
            }
            catch
            {
            }
        }

        private string Serialize()
        {
            var arr = new Windows.Data.Json.JsonArray();
            foreach (var item in Entries)
            {
                var obj = new Windows.Data.Json.JsonObject();
                obj.SetNamedValue("url", Windows.Data.Json.JsonValue.CreateStringValue(item.Url));
                obj.SetNamedValue("title", Windows.Data.Json.JsonValue.CreateStringValue(item.Title));
                obj.SetNamedValue("visited", Windows.Data.Json.JsonValue.CreateStringValue(item.VisitedAt.ToString("o")));
                arr.Add(obj);
            }
            return arr.Stringify();
        }

        private void Deserialize(string json)
        {
            Entries.Clear();
            try
            {
                var arr = Windows.Data.Json.JsonArray.Parse(json);
                foreach (var value in arr)
                {
                    var obj = value.GetObject();
                    var item = new HistoryItem
                    {
                        Url = obj.GetNamedValue("url").GetString(),
                        Title = obj.GetNamedValue("title").GetString(),
                    };
                    DateTime parsed;
                    if (DateTime.TryParse(obj.GetNamedValue("visited").GetString(), out parsed))
                    {
                        item.VisitedAt = parsed;
                    }
                    Entries.Add(item);
                }
            }
            catch
            {
            }
        }
    }

    internal static class TaskExtensions
    {
        public static async void DoNotWait(this Task task)
        {
            try
            {
                await task;
            }
            catch
            {
            }
        }
    }
}

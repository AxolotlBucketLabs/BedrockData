package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"log"
	"log/slog"
	"os"
	"path/filepath"
	"reflect"
	"runtime/debug"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/sandertv/go-raknet"
	"github.com/sandertv/gophertunnel/minecraft"
	"github.com/sandertv/gophertunnel/minecraft/auth"
	"github.com/sandertv/gophertunnel/minecraft/nbt"
	"github.com/sandertv/gophertunnel/minecraft/protocol"
	"github.com/sandertv/gophertunnel/minecraft/protocol/login"
	"github.com/sandertv/gophertunnel/minecraft/protocol/packet"
	"golang.org/x/oauth2"
)

func gophertunnelVersion() string {
	info, ok := debug.ReadBuildInfo()
	if !ok {
		return "unknown"
	}
	for _, dependency := range info.Deps {
		if dependency.Path == "github.com/sandertv/gophertunnel" {
			return dependency.Version
		}
	}
	return "unknown"
}

type itemRecord struct {
	Name           string         `json:"Name"`
	RuntimeID      int16          `json:"RuntimeID"`
	ComponentBased bool           `json:"ComponentBased"`
	Version        int32          `json:"Version"`
	Data           map[string]any `json:"Data"`
}

type blockRecord struct {
	Name       string         `json:"Name"`
	Properties map[string]any `json:"Properties"`
}

type exportMetadata struct {
	ExportedAtUTC         string `json:"ExportedAtUTC"`
	Gophertunnel          string `json:"Gophertunnel"`
	ClientVersion         string `json:"ClientVersion"`
	ClientProtocol        int    `json:"ClientProtocol"`
	ServerBaseGameVersion string `json:"ServerBaseGameVersion,omitempty"`
	ItemCount             int    `json:"ItemCount"`
	ComponentItemCount    int    `json:"ComponentItemCount"`
	CustomBlockCount      int    `json:"CustomBlockCount"`
	EntityIdentifierCount int    `json:"EntityIdentifierCount"`
}

const microsoftRefreshTokenEnvironmentVariable = "BEDROCKDATA_MICROSOFT_REFRESH_TOKEN"

func main() {
	log.SetFlags(0)

	address := flag.String("address", "http://127.0.0.1:19132", "Bedrock server address: HTTP URL for NetherNet or host:port for RakNet")
	transport := flag.String("transport", "nethernet", "Connection transport: nethernet or raknet")
	output := flag.String("out", "Code", "Output directory")
	useAuth := flag.Bool("auth", false, "Use a saved Microsoft login or start device-code sign-in")
	refreshTokenOnly := flag.Bool("refresh-token-only", false, "Refresh the Microsoft login from BEDROCKDATA_MICROSOFT_REFRESH_TOKEN without connecting to a server")
	refreshTokenOutput := flag.String("refresh-token-out", "", "Write an updated Microsoft refresh token to this file for secret rotation")
	timeout := flag.Duration("timeout", 10*time.Minute, "Maximum time allowed for authentication, login, and spawn")
	flag.Usage = func() {
		fmt.Fprintf(flag.CommandLine.Output(), "Export Bedrock item, entity, and custom block registries from a server using Gophertunnel %s.\n\n", gophertunnelVersion())
		fmt.Fprintf(flag.CommandLine.Output(), "Usage: %s [options]\n\nOptions:\n", os.Args[0])
		flag.PrintDefaults()
		fmt.Fprintf(flag.CommandLine.Output(), "\nSupported Bedrock version: %s, protocol %d.\n", protocol.CurrentVersion, protocol.CurrentProtocol)
	}
	flag.Parse()

	if flag.NArg() != 0 {
		fatalf("unexpected arguments: %s", strings.Join(flag.Args(), " "))
	}
	if *timeout <= 0 {
		fatalf("timeout must be greater than zero")
	}
	if *transport != "raknet" && *transport != "nethernet" {
		fatalf("transport must be raknet or nethernet")
	}
	ctx, cancel := context.WithTimeout(context.Background(), *timeout)
	defer cancel()
	if *refreshTokenOnly {
		refreshToken := strings.TrimSpace(os.Getenv(microsoftRefreshTokenEnvironmentVariable))
		if refreshToken == "" {
			fatalf("%s is required for Microsoft token refresh", microsoftRefreshTokenEnvironmentVariable)
		}
		if *refreshTokenOutput == "" {
			fatalf("-refresh-token-out is required for Microsoft token refresh")
		}
		refreshedToken, err := refreshMicrosoftToken(refreshToken)
		if err != nil {
			fatalf("could not refresh Microsoft login: %v", err)
		}
		if err := writeRefreshToken(*refreshTokenOutput, refreshedToken.RefreshToken); err != nil {
			fatalf("could not save updated Microsoft login: %v", err)
		}
		log.Print("Microsoft login was refreshed.")
		return
	}
	pingCtx, cancelPing := context.WithTimeout(ctx, 5*time.Second)
	serverPong, err := pingServer(pingCtx, *transport, *address)
	cancelPing()
	if err != nil {
		if *transport == "nethernet" {
			log.Printf("NetherNet status was unavailable, so protocol compatibility will be checked during login: %v", err)
		} else {
			fatalf("could not query %s over %s: %v", *address, *transport, err)
		}
	} else {
		serverVersion, serverProtocol, err := parseServerPong(serverPong)
		if err != nil {
			fatalf("could not read server version from its status response: %v", err)
		}
		if serverProtocol != protocol.CurrentProtocol {
			fatalf("server reports Bedrock %s protocol %d, but Gophertunnel %s supports Bedrock %s protocol %d", serverVersion, serverProtocol, gophertunnelVersion(), protocol.CurrentVersion, protocol.CurrentProtocol)
		}
	}
	// Axolotl-PM requires a valid arm size and skin colour during login.
	dialer := minecraft.Dialer{ClientData: login.ClientData{ArmSize: "wide", SkinColour: "#000000"}}
	if *useAuth {
		if refreshToken := strings.TrimSpace(os.Getenv(microsoftRefreshTokenEnvironmentVariable)); refreshToken != "" {
			if *refreshTokenOutput == "" {
				fatalf("-refresh-token-out is required when %s is set", microsoftRefreshTokenEnvironmentVariable)
			}
			liveToken, err := refreshMicrosoftToken(refreshToken)
			if err != nil {
				fatalf("could not refresh Microsoft login: %v", err)
			}
			if err := writeRefreshToken(*refreshTokenOutput, liveToken.RefreshToken); err != nil {
				fatalf("could not save updated Microsoft login: %v", err)
			}
			log.Print("Using the configured Microsoft refresh token.")
			dialer.TokenSource = &persistentTokenSource{
				source: auth.RefreshTokenSourceWriter(liveToken, io.Discard),
				persist: func(token *oauth2.Token) error {
					return writeRefreshToken(*refreshTokenOutput, token.RefreshToken)
				},
			}
		} else {
			liveToken, err := loadTokenCache()
			if err != nil {
				log.Print("Saved Microsoft login could not be loaded. A new device sign-in is required.")
				liveToken = nil
			}
			if liveToken != nil {
				refreshedToken, err := auth.RefreshTokenSourceWriter(liveToken, io.Discard).Token()
				if err != nil {
					log.Print("Saved Microsoft login could not be refreshed. A new device sign-in is required.")
					liveToken = nil
				} else {
					liveToken = refreshedToken
					log.Print("Using the saved Microsoft login.")
				}
			}
			if liveToken == nil {
				liveToken, err = auth.RequestLiveTokenContext(ctx, os.Stdout)
				if err != nil {
					fatalf("Microsoft device-code login failed: %v", err)
				}
			}
			if err := saveTokenCache(liveToken); err != nil {
				log.Printf("Could not save the encrypted Microsoft login cache: %v", err)
			}
			dialer.TokenSource = &persistentTokenSource{
				source:  auth.RefreshTokenSourceWriter(liveToken, io.Discard),
				persist: saveTokenCache,
			}
		}
	}
	conn, err := dialer.DialContext(ctx, *transport, *address)
	if err != nil {
		fatalf("could not connect to %s over %s: %v", *address, *transport, err)
	}
	defer conn.Close()

	if err := conn.DoSpawnContext(ctx); err != nil {
		fatalf("server login did not reach the spawn state: %v", err)
	}
	entityIdentifiers, rawEntityIdentifiers, err := readEntityIdentifiers(ctx, conn)
	if err != nil {
		fatalf("could not read entity identifiers: %v", err)
	}

	gameData := conn.GameData()
	if len(gameData.Items) == 0 {
		fatalf("the server did not provide an item registry")
	}
	if err := export(*output, gameData.Items, gameData.CustomBlocks, entityIdentifiers, rawEntityIdentifiers, gameData.BaseGameVersion); err != nil {
		fatalf("could not write registry export: %v", err)
	}

	componentCount := 0
	for _, item := range gameData.Items {
		if item.ComponentBased || len(item.Data) > 0 {
			componentCount++
		}
	}
	entityCount := countEntityIdentifiers(entityIdentifiers)
	log.Printf("Exported %d item entries, %d component items, %d custom blocks, and %d entity identifiers to %s", len(gameData.Items), componentCount, len(gameData.CustomBlocks), entityCount, *output)
}

type persistentTokenSource struct {
	mu      sync.Mutex
	source  oauth2.TokenSource
	persist func(*oauth2.Token) error
}

func (source *persistentTokenSource) Token() (*oauth2.Token, error) {
	source.mu.Lock()
	defer source.mu.Unlock()
	token, err := source.source.Token()
	if err != nil {
		return nil, err
	}
	if source.persist != nil {
		if err := source.persist(token); err != nil {
			log.Printf("Could not persist the refreshed Microsoft login: %v", err)
		}
	}
	return token, nil
}

func refreshMicrosoftToken(refreshToken string) (*oauth2.Token, error) {
	token, err := auth.RefreshTokenSourceWriter(&oauth2.Token{RefreshToken: refreshToken}, io.Discard).Token()
	if err != nil {
		return nil, err
	}
	if token.RefreshToken == "" {
		token.RefreshToken = refreshToken
	}
	return token, nil
}

func writeRefreshToken(path string, refreshToken string) error {
	if strings.TrimSpace(path) == "" {
		return fmt.Errorf("refresh-token output path is empty")
	}
	if refreshToken == "" {
		return fmt.Errorf("Microsoft login did not contain a refresh token")
	}
	absolutePath, err := filepath.Abs(path)
	if err != nil {
		return fmt.Errorf("resolve refresh-token output path: %w", err)
	}
	directory := filepath.Dir(absolutePath)
	if err := os.MkdirAll(directory, 0o700); err != nil {
		return fmt.Errorf("create refresh-token output directory: %w", err)
	}
	temporaryFile, err := os.CreateTemp(directory, "bedrockdata-refresh-token-*.tmp")
	if err != nil {
		return fmt.Errorf("create temporary refresh-token file: %w", err)
	}
	temporaryPath := temporaryFile.Name()
	defer os.Remove(temporaryPath)
	if err := temporaryFile.Chmod(0o600); err != nil {
		_ = temporaryFile.Close()
		return fmt.Errorf("restrict temporary refresh-token file permissions: %w", err)
	}
	secret := []byte(refreshToken)
	defer clear(secret)
	if _, err := temporaryFile.Write(secret); err != nil {
		_ = temporaryFile.Close()
		return fmt.Errorf("write temporary refresh-token file: %w", err)
	}
	if err := temporaryFile.Sync(); err != nil {
		_ = temporaryFile.Close()
		return fmt.Errorf("flush temporary refresh-token file: %w", err)
	}
	if err := temporaryFile.Close(); err != nil {
		return fmt.Errorf("close temporary refresh-token file: %w", err)
	}
	if err := os.Remove(absolutePath); err != nil && !os.IsNotExist(err) {
		return fmt.Errorf("replace previous refresh-token file: %w", err)
	}
	if err := os.Rename(temporaryPath, absolutePath); err != nil {
		return fmt.Errorf("install updated refresh-token file: %w", err)
	}
	return nil
}

func readEntityIdentifiers(ctx context.Context, conn *minecraft.Conn) (map[string]any, []byte, error) {
	deadline := time.Now().Add(30 * time.Second)
	if contextDeadline, ok := ctx.Deadline(); ok && contextDeadline.Before(deadline) {
		deadline = contextDeadline
	}
	if err := conn.SetReadDeadline(deadline); err != nil {
		return nil, nil, fmt.Errorf("set packet read deadline: %w", err)
	}
	defer func() {
		_ = conn.SetReadDeadline(time.Time{})
	}()

	for {
		pk, err := conn.ReadPacket()
		if err != nil {
			return nil, nil, fmt.Errorf("wait for AvailableActorIdentifiers packet: %w", err)
		}
		identifiers, ok := pk.(*packet.AvailableActorIdentifiers)
		if !ok {
			continue
		}
		var data map[string]any
		if err := nbt.Unmarshal(identifiers.SerialisedEntityIdentifiers, &data); err != nil {
			return nil, nil, fmt.Errorf("decode AvailableActorIdentifiers network NBT: %w", err)
		}
		return data, append([]byte(nil), identifiers.SerialisedEntityIdentifiers...), nil
	}
}

func countEntityIdentifiers(data map[string]any) int {
	identifierList, ok := data["idlist"].([]any)
	if !ok {
		return 0
	}
	return len(identifierList)
}

func pingServer(ctx context.Context, transport string, address string) ([]byte, error) {
	switch transport {
	case "raknet":
		return (raknet.Dialer{ErrorLog: slog.Default()}).PingContext(ctx, address)
	case "nethernet":
		return (minecraft.NetherNet{}).PingContext(ctx, address)
	default:
		return nil, fmt.Errorf("unsupported transport %q", transport)
	}
}

func parseServerPong(pong []byte) (string, int, error) {
	parts := strings.Split(string(pong), ";")
	if len(parts) < 4 || parts[0] != "MCPE" {
		return "", 0, fmt.Errorf("malformed pong data")
	}
	serverProtocol, err := strconv.Atoi(parts[2])
	if err != nil {
		return "", 0, fmt.Errorf("parse server protocol %q: %w", parts[2], err)
	}
	return parts[3], serverProtocol, nil
}

func export(output string, items []protocol.ItemEntry, blocks []protocol.BlockEntry, entityIdentifiers map[string]any, rawEntityIdentifiers []byte, baseGameVersion string) error {
	root, err := filepath.Abs(output)
	if err != nil {
		return fmt.Errorf("resolve output directory: %w", err)
	}
	if err := os.MkdirAll(root, 0o755); err != nil {
		return fmt.Errorf("create output directory: %w", err)
	}

	itemRecords := make([]itemRecord, 0, len(items))
	customItems := make([]protocol.ItemEntry, 0)
	for _, item := range items {
		data := item.Data
		if data == nil {
			data = map[string]any{}
		}
		itemRecords = append(itemRecords, itemRecord{
			Name: item.Name, RuntimeID: item.RuntimeID, ComponentBased: item.ComponentBased,
			Version: item.Version, Data: data,
		})
		if item.ComponentBased || len(data) > 0 {
			customItems = append(customItems, item)
		}
	}

	blockRecords := make([]blockRecord, 0, len(blocks))
	for _, block := range blocks {
		properties := block.Properties
		if properties == nil {
			properties = map[string]any{}
		}
		blockRecords = append(blockRecords, blockRecord{Name: block.Name, Properties: properties})
	}

	if err := writeJSON(filepath.Join(root, "Extracted_Data", "items_data.json"), itemRecords); err != nil {
		return err
	}
	if err := writeJSON(filepath.Join(root, "Extracted_Data", "blocks_data.json"), blockRecords); err != nil {
		return err
	}
	if err := writeJSON(filepath.Join(root, "Extracted_Data", "entities_data.json"), entityIdentifiers); err != nil {
		return err
	}
	if err := writeFile(filepath.Join(root, "Extracted_Data", "entities.nbt"), rawEntityIdentifiers); err != nil {
		return err
	}
	entitiesSNBT, err := formatSNBT(entityIdentifiers)
	if err != nil {
		return fmt.Errorf("format entity identifiers as SNBT: %w", err)
	}
	if err := writeFile(filepath.Join(root, "Extracted_Data", "entities.snbt"), []byte(entitiesSNBT+"\n")); err != nil {
		return err
	}
	if err := writeJSON(filepath.Join(root, "Extracted_Data", "export_metadata.json"), exportMetadata{
		ExportedAtUTC:         time.Now().UTC().Format(time.RFC3339),
		Gophertunnel:          gophertunnelVersion(),
		ClientVersion:         protocol.CurrentVersion,
		ClientProtocol:        protocol.CurrentProtocol,
		ServerBaseGameVersion: baseGameVersion,
		ItemCount:             len(items),
		ComponentItemCount:    len(customItems),
		CustomBlockCount:      len(blocks),
		EntityIdentifierCount: countEntityIdentifiers(entityIdentifiers),
	}); err != nil {
		return err
	}

	if err := exportItems(root, customItems); err != nil {
		return err
	}
	return exportBlocks(root, blocks)
}

func exportItems(root string, items []protocol.ItemEntry) error {
	files := uniqueFileNames(itemNames(items))
	for _, item := range items {
		data := item.Data
		if data == nil {
			data = map[string]any{}
		}
		base := files[item.Name]
		if err := writeJSON(filepath.Join(root, "Data_Items", "custom_items", base+"_data.json"), data); err != nil {
			return err
		}
		if err := writeNBT(filepath.Join(root, "Data_Items", "custom_items_nbt", base+".nbt"), data); err != nil {
			return err
		}
		snbtText, err := formatSNBT(data)
		if err != nil {
			return fmt.Errorf("format item %q as SNBT: %w", item.Name, err)
		}
		if err := writeFile(filepath.Join(root, "Data_Items", "custom_items_snbt", base+".snbt"), []byte(snbtText+"\n")); err != nil {
			return err
		}
	}
	return nil
}

func exportBlocks(root string, blocks []protocol.BlockEntry) error {
	files := uniqueFileNames(blockNames(blocks))
	for _, block := range blocks {
		properties := block.Properties
		if properties == nil {
			properties = map[string]any{}
		}
		base := files[block.Name]
		if err := writeJSON(filepath.Join(root, "Data_Blocks", "custom_blocks", base+"_data.json"), properties); err != nil {
			return err
		}
		if err := writeNBT(filepath.Join(root, "Data_Blocks", "custom_blocks_nbt", base+".nbt"), properties); err != nil {
			return err
		}
		snbtText, err := formatSNBT(properties)
		if err != nil {
			return fmt.Errorf("format block %q as SNBT: %w", block.Name, err)
		}
		if err := writeFile(filepath.Join(root, "Data_Blocks", "custom_blocks_snbt", base+".snbt"), []byte(snbtText+"\n")); err != nil {
			return err
		}
	}
	return nil
}

func itemNames(items []protocol.ItemEntry) []string {
	names := make([]string, len(items))
	for i, item := range items {
		names[i] = item.Name
	}
	return names
}

func blockNames(blocks []protocol.BlockEntry) []string {
	names := make([]string, len(blocks))
	for i, block := range blocks {
		names[i] = block.Name
	}
	return names
}

func uniqueFileNames(identifiers []string) map[string]string {
	leafCounts := make(map[string]int, len(identifiers))
	for _, identifier := range identifiers {
		leaf := sanitizeFileName(identifierLeaf(identifier))
		leafCounts[strings.ToLower(leaf)]++
	}

	names := make(map[string]string, len(identifiers))
	used := make(map[string]struct{}, len(identifiers))
	for _, identifier := range identifiers {
		leaf := sanitizeFileName(identifierLeaf(identifier))
		base := leaf
		if leafCounts[strings.ToLower(leaf)] > 1 {
			base = sanitizeFileName(strings.ReplaceAll(identifier, ":", "__"))
		}
		candidate := base
		for suffix := 2; ; suffix++ {
			key := strings.ToLower(candidate)
			if _, ok := used[key]; !ok {
				used[key] = struct{}{}
				names[identifier] = candidate
				break
			}
			candidate = fmt.Sprintf("%s_%d", base, suffix)
		}
	}
	return names
}

func identifierLeaf(identifier string) string {
	if index := strings.LastIndexByte(identifier, ':'); index >= 0 {
		return identifier[index+1:]
	}
	return identifier
}

func sanitizeFileName(name string) string {
	var builder strings.Builder
	for _, r := range name {
		if r >= 'a' && r <= 'z' || r >= 'A' && r <= 'Z' || r >= '0' && r <= '9' || r == '-' || r == '_' || r == '.' {
			builder.WriteRune(r)
		} else {
			builder.WriteByte('_')
		}
	}
	if builder.Len() == 0 || builder.String() == "." || builder.String() == ".." {
		return "unnamed"
	}
	return builder.String()
}

func writeJSON(path string, value any) error {
	data, err := json.MarshalIndent(jsonSafe(value), "", "  ")
	if err != nil {
		return fmt.Errorf("encode JSON for %s: %w", path, err)
	}
	return writeFile(path, append(data, '\n'))
}

func jsonSafe(value any) any {
	switch value := value.(type) {
	case map[string]any:
		result := make(map[string]any, len(value))
		for key, entry := range value {
			result[key] = jsonSafe(entry)
		}
		return result
	case []byte:
		result := make([]int, len(value))
		for index, entry := range value {
			result[index] = int(int8(entry))
		}
		return result
	case byte:
		return int(int8(value))
	case []any:
		result := make([]any, len(value))
		for index, entry := range value {
			result[index] = jsonSafe(entry)
		}
		return result
	default:
		reflected := reflect.ValueOf(value)
		if !reflected.IsValid() || reflected.Kind() != reflect.Slice {
			return value
		}
		result := make([]any, reflected.Len())
		for index := range reflected.Len() {
			result[index] = jsonSafe(reflected.Index(index).Interface())
		}
		return result
	}
}

func writeNBT(path string, value map[string]any) error {
	if value == nil {
		value = map[string]any{}
	}
	data, err := nbt.Marshal(value)
	if err != nil {
		return fmt.Errorf("encode NBT for %s: %w", path, err)
	}
	return writeFile(path, data)
}

func formatSNBT(value any) (string, error) {
	text, _, err := renderSNBT(value, 0)
	return text, err
}

func renderSNBT(value any, depth int) (string, string, error) {
	switch value := value.(type) {
	case map[string]any:
		keys := make([]string, 0, len(value))
		for key := range value {
			keys = append(keys, key)
		}
		sort.Strings(keys)
		if len(keys) == 0 {
			return "{} // Compound", "Compound", nil
		}
		lines := []string{"{ // Compound"}
		for index, key := range keys {
			child, _, err := renderSNBT(value[key], depth+1)
			if err != nil {
				return "", "", fmt.Errorf("field %q: %w", key, err)
			}
			lines = append(lines, indent(depth+1)+formatKey(key)+": "+child)
			if index < len(keys)-1 {
				lines[len(lines)-1] += ","
			}
		}
		lines = append(lines, indent(depth)+"}")
		return strings.Join(lines, "\n"), "Compound", nil
	case []byte:
		values := make([]string, len(value))
		for index, entry := range value {
			values[index] = fmt.Sprintf("%db", int8(entry))
		}
		return "[B; " + strings.Join(values, ", ") + "] // ByteArray", "ByteArray", nil
	case []int32:
		values := make([]string, len(value))
		for index, entry := range value {
			values[index] = strconv.FormatInt(int64(entry), 10)
		}
		return "[I; " + strings.Join(values, ", ") + "] // IntArray", "IntArray", nil
	case []int64:
		values := make([]string, len(value))
		for index, entry := range value {
			values[index] = strconv.FormatInt(entry, 10) + "L"
		}
		return "[L; " + strings.Join(values, ", ") + "] // LongArray", "LongArray", nil
	case []any:
		return renderList(value, depth)
	case bool:
		if value {
			return "1b // Byte", "Byte", nil
		}
		return "0b // Byte", "Byte", nil
	case byte:
		return fmt.Sprintf("%db // Byte", int8(value)), "Byte", nil
	case int8:
		return fmt.Sprintf("%db // Byte", value), "Byte", nil
	case int16:
		return fmt.Sprintf("%ds // Short", value), "Short", nil
	case int32:
		return fmt.Sprintf("%d // Int", value), "Int", nil
	case int64:
		return fmt.Sprintf("%dL // Long", value), "Long", nil
	case float32:
		return strconv.FormatFloat(float64(value), 'f', -1, 32) + "f // Float", "Float", nil
	case float64:
		return strconv.FormatFloat(value, 'f', -1, 64) + "d // Double", "Double", nil
	case string:
		return strconv.Quote(value) + " // String", "String", nil
	default:
		reflected := reflect.ValueOf(value)
		if reflected.IsValid() && reflected.Kind() == reflect.Slice {
			items := make([]any, reflected.Len())
			for index := range reflected.Len() {
				items[index] = reflected.Index(index).Interface()
			}
			return renderList(items, depth)
		}
		return "", "", fmt.Errorf("unsupported NBT value %T", value)
	}
}

func renderList(values []any, depth int) (string, string, error) {
	if len(values) == 0 {
		return "[] // List", "List", nil
	}
	_, elementType, err := renderSNBT(values[0], depth+1)
	if err != nil {
		return "", "", err
	}
	lines := []string{"[ // List<" + elementType + ">"}
	for index, value := range values {
		text, currentType, err := renderSNBT(value, depth+1)
		if err != nil {
			return "", "", fmt.Errorf("list element %d: %w", index, err)
		}
		if currentType != elementType {
			return "", "", fmt.Errorf("list element %d has NBT type %s, expected %s", index, currentType, elementType)
		}
		lines = append(lines, indent(depth+1)+text)
		if index < len(values)-1 {
			lines[len(lines)-1] += ","
		}
	}
	lines = append(lines, indent(depth)+"]")
	return strings.Join(lines, "\n"), "List", nil
}

func formatKey(key string) string {
	for _, r := range key {
		if r >= 'a' && r <= 'z' || r >= 'A' && r <= 'Z' || r >= '0' && r <= '9' || strings.ContainsRune("_+-.:", r) {
			continue
		}
		return strconv.Quote(key)
	}
	if key == "" {
		return strconv.Quote(key)
	}
	return key
}

func indent(depth int) string {
	return strings.Repeat("\t", depth)
}

func writeFile(path string, data []byte) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return fmt.Errorf("create directory for %s: %w", path, err)
	}
	if err := os.WriteFile(path, data, 0o644); err != nil {
		return fmt.Errorf("write %s: %w", path, err)
	}
	return nil
}

func fatalf(format string, args ...any) {
	log.SetFlags(0)
	log.Printf("Error: "+format, args...)
	os.Exit(1)
}

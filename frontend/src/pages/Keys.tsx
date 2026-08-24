import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import {
  CopyOutlined,
  EditOutlined,
  EyeOutlined,
  PlusOutlined,
  ReloadOutlined,
  SyncOutlined,
} from "@ant-design/icons";
import {
  outlineApi,
  type CreateOutlineKeyBody,
  type OutlineKeyItem,
  type OutlineStatus,
} from "@/api/outline";
import { useAuth } from "@/store/auth";

const { Text, Paragraph } = Typography;

/** Clipboard API 在非 HTTPS / 部分浏览器会失败，用 textarea 回退保证能复制完整串。 */
async function copyText(text: string): Promise<boolean> {
  if (!text) return false;
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // fall through
  }
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    document.body.appendChild(ta);
    ta.select();
    ta.setSelectionRange(0, text.length);
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    return ok;
  } catch {
    return false;
  }
}

export function KeysPage() {
  const [rows, setRows] = useState<OutlineKeyItem[]>([]);
  const [status, setStatus] = useState<OutlineStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [hostOpen, setHostOpen] = useState(false);
  const [viewKey, setViewKey] = useState<OutlineKeyItem | null>(null);
  const [form] = Form.useForm<CreateOutlineKeyBody>();
  const [hostForm] = Form.useForm<{ host: string }>();
  const [submitting, setSubmitting] = useState(false);
  const [hostSaving, setHostSaving] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const setToken = useAuth((s) => s.setToken);

  const refresh = async () => {
    setLoading(true);
    const [st, list] = await Promise.allSettled([outlineApi.status(), outlineApi.list()]);
    if (st.status === "fulfilled") setStatus(st.value);
    else {
      setStatus(null);
      message.error(`状态接口异常：${st.reason?.response?.data?.detail ?? st.reason?.message ?? "加载失败"}`);
    }
    if (list.status === "fulfilled") setRows(list.value);
    else {
      message.error(`密钥列表异常：${list.reason?.response?.data?.detail ?? list.reason?.message ?? "加载失败"}`);
    }
    setLoading(false);
  };

  useEffect(() => {
    refresh();
  }, []);

  const copySs = async (url: string) => {
    const ok = await copyText(url);
    if (ok) {
      message.success("已复制完整 ss:// 访问密钥");
    } else {
      message.error("自动复制失败，请在弹窗中手动全选复制");
    }
    return ok;
  };

  const submit = async () => {
    const v = await form.validateFields();
    setSubmitting(true);
    try {
      const body: CreateOutlineKeyBody = {
        name: v.name?.trim() || "",
      };
      if (v.port) body.port = Number(v.port);
      const row = await outlineApi.create(body);
      message.success("已生成密钥");
      setCreateOpen(false);
      form.resetFields();
      setRows((prev) => [row, ...prev]);
      setViewKey(row);
      await copySs(row.access_url);
      refresh();
    } catch (e: any) {
      message.error(e.response?.data?.detail ?? "生成失败");
    } finally {
      setSubmitting(false);
    }
  };

  const sync = async () => {
    setSyncing(true);
    try {
      const list = await outlineApi.sync();
      setRows(list);
      message.success(`已从 Outline 同步 ${list.length} 把密钥`);
      refresh();
    } catch (e: any) {
      message.error(e.response?.data?.detail ?? "同步失败");
    } finally {
      setSyncing(false);
    }
  };

  const remove = async (id: string) => {
    try {
      await outlineApi.remove(id);
      message.success("已删除");
      if (viewKey?.id === id) setViewKey(null);
      refresh();
    } catch (e: any) {
      message.error(e.response?.data?.detail ?? "删除失败");
    }
  };

  const openHostModal = () => {
    const current = status?.api_url_host?.split(":")[0] || "";
    hostForm.setFieldsValue({ host: current });
    setHostOpen(true);
  };

  const submitHost = async () => {
    const v = await hostForm.validateFields();
    setHostSaving(true);
    try {
      const res = await outlineApi.updateHost(v.host.trim());
      setRows(res.keys);
      setHostOpen(false);
      const parts = [
        `IP 已从 ${res.old_host || "（未配置）"} 改为 ${res.new_host}`,
        `已更新 ${res.keys_updated} 把本地 ss://`,
      ];
      if (res.ping_ok) parts.push(res.ping_message);
      else parts.push(`连通检查失败：${res.ping_message}`);
      if (!res.remote_hostname_ok) parts.push(`远端 hostname：${res.remote_hostname_message}`);
      if (res.ping_ok && res.remote_hostname_ok) {
        message.success(parts.join("；"));
      } else {
        message.warning(parts.join("；"));
      }
      refresh();
    } catch (e: any) {
      message.error(
        e.response?.data?.detail ?? (e.code === "ECONNABORTED" ? "保存超时，请检查 Outline API 是否可连通" : "修改 IP 失败"),
      );
    } finally {
      setHostSaving(false);
    }
  };

  return (
    <div style={{ padding: 24, minHeight: "100vh", background: "#f5f5f5" }}>
    <Card
      title="Outline VPN 密钥"
      loading={loading}
      extra={
        <Space>
          <Button icon={<EditOutlined />} onClick={openHostModal}>
            {status?.configured ? "修改 IP" : "配置服务器"}
          </Button>
          <Button icon={<ReloadOutlined />} onClick={refresh}>
            刷新
          </Button>
          <Button icon={<SyncOutlined />} loading={syncing} onClick={sync}>
            从服务器同步
          </Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>
            生成密钥
          </Button>
          <Button onClick={() => setToken(null)}>退出</Button>
        </Space>
      }
    >
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 16 }}
        message="在后台一键生成 Outline 访问密钥（ss://），无需登录服务器"
        description={
          <span>
            点右上「配置服务器」粘贴 Outline Server <code>access.txt</code> 里的 apiUrl。
            更换公网地址后点「修改 IP」。
            解不开的旧密钥可删除后重新生成。
          </span>
        }
      />

      {status && (
        <Paragraph>
          状态：{" "}
          {status.ok ? (
            <Tag color="success">已连接</Tag>
          ) : status.configured ? (
            <Tag color="error">连接失败</Tag>
          ) : (
            <Tag color="warning">未配置</Tag>
          )}
          <Text type="secondary">{status.message}</Text>
          {status.api_url_host && (
            <Text type="secondary"> · {status.api_url_host}</Text>
          )}
          {status.remote_key_count != null && (
            <Text type="secondary"> · 远端 {status.remote_key_count} 把</Text>
          )}
        </Paragraph>
      )}

      <Table
        rowKey="id"
        dataSource={rows}
        pagination={false}
        size="middle"
        scroll={{ x: 960 }}
        columns={[
          { title: "备注", dataIndex: "name", width: 100, render: (v) => v || "—" },
          { title: "远端 ID", dataIndex: "outline_key_id", width: 80 },
          { title: "端口", dataIndex: "port", width: 72 },
          { title: "加密", dataIndex: "method", width: 180, ellipsis: true },
          {
            title: "ss:// 访问密钥",
            dataIndex: "access_url",
            ellipsis: true,
            render: (url: string) => (
              <Text code style={{ fontSize: 12 }} ellipsis={{ tooltip: url }}>
                {url}
              </Text>
            ),
          },
          {
            title: "操作",
            width: 280,
            fixed: "right",
            render: (_, row) => (
              <Space wrap>
                <Button
                  type="primary"
                  size="small"
                  icon={<CopyOutlined />}
                  onClick={() => copySs(row.access_url)}
                >
                  复制完整 ss://
                </Button>
                <Button size="small" icon={<EyeOutlined />} onClick={() => setViewKey(row)}>
                  查看
                </Button>
                <Popconfirm title="同时从 Outline 服务器删除？" onConfirm={() => remove(row.id)}>
                  <Button danger size="small">
                    删除
                  </Button>
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />

      <Modal
        open={hostOpen}
        title={status?.configured ? "修改 Outline 公网 IP" : "配置 Outline 服务器"}
        onCancel={() => setHostOpen(false)}
        onOk={submitHost}
        confirmLoading={hostSaving}
        okText="保存"
        destroyOnClose
      >
        <Alert
          type={status?.configured ? "warning" : "info"}
          showIcon
          style={{ marginBottom: 16 }}
          message="两种填法都可以："
          description={
            <span>
              1）只填新公网 IP 或主机名，沿用现有 apiUrl 的端口和路径；
              <br />
              2）从 Outline Server 的 <code>access.txt</code> 直接粘贴整段 <code>apiUrl</code>
              （<code>https://HOST:PORT/PATH</code>）——首次配置用这种。
              <br />
              保存后自动改写本地能解开的 ss://；解不开的旧密钥会跳过，删除或重新生成即可。
              客户端需重新复制新的 ss://。
            </span>
          }
        />
        <Form form={hostForm} layout="vertical">
          <Form.Item label="当前主机">
            <Input
              value={status?.api_url_host?.split(":")[0] || "（未配置）"}
              disabled
            />
          </Form.Item>
          <Form.Item
            label="新 IP / 主机名 / 整段 apiUrl"
            name="host"
            rules={[{ required: true, message: "请输入新 IP 或粘贴 apiUrl" }]}
          >
            <Input
              placeholder="203.0.113.10  or  https://203.0.113.10:PORT/PATH"
              maxLength={512}
              autoFocus
            />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        open={createOpen}
        title="生成 Outline 密钥"
        onCancel={() => setCreateOpen(false)}
        onOk={submit}
        confirmLoading={submitting}
        okText="生成"
        destroyOnClose
      >
        <Form form={form} layout="vertical">
          <Form.Item label="备注名" name="name" tooltip="例如 mac / phone / 同事A">
            <Input placeholder="可选" maxLength={64} />
          </Form.Item>
          <Form.Item
            label="专用端口"
            name="port"
            tooltip="留空 = 共用默认端口（推荐）。填写如 8888 时，会在创建密钥时指定该端口；安全组需放行该端口的 TCP+UDP。不能事后改已有密钥的端口。"
          >
            <InputNumber min={1} max={65535} style={{ width: "100%" }} placeholder="留空=共享默认端口" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        open={!!viewKey}
        title={viewKey ? `访问密钥${viewKey.name ? ` · ${viewKey.name}` : ""}` : "访问密钥"}
        onCancel={() => setViewKey(null)}
        footer={[
          <Button key="close" onClick={() => setViewKey(null)}>
            关闭
          </Button>,
          <Button
            key="copy"
            type="primary"
            icon={<CopyOutlined />}
            onClick={() => viewKey && copySs(viewKey.access_url)}
          >
            复制完整 ss://
          </Button>,
        ]}
        width={640}
        destroyOnClose
      >
        {viewKey && (
          <>
            <Paragraph type="secondary" style={{ marginBottom: 8 }}>
              端口 {viewKey.port} · {viewKey.method} · 远端 ID {viewKey.outline_key_id}
            </Paragraph>
            <Input.TextArea
              value={viewKey.access_url}
              readOnly
              autoSize={{ minRows: 3, maxRows: 8 }}
              onFocus={(e) => e.target.select()}
              style={{ fontFamily: "monospace", fontSize: 12 }}
            />
            <Paragraph type="secondary" style={{ marginTop: 8, marginBottom: 0 }}>
              可点上方按钮一键复制；若失败，点选文本框全选后手动复制，粘贴到 Outline Client。
            </Paragraph>
          </>
        )}
      </Modal>
    </Card>
    </div>
  );
}

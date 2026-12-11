from pathlib import Path
from unittest.mock import Mock

import pytest

from src.converters.base.tools import prepare_base_infobase
from src.converters.base.converter import Logger


@pytest.mark.parametrize('kind', ['cf', 'xml', 'edt'])
def test_base_config_loads_correct_format_and_applies(tmp_path, kind):
    source = tmp_path / 'source'
    source.mkdir()
    xml = '<MetaDataObject><Configuration><Properties><Name>Test</Name></Properties></Configuration></MetaDataObject>'
    config = source
    if kind == 'cf':
        config = source / 'test.cf'
        config.touch()
    elif kind == 'xml':
        (source / 'Configuration.xml').write_text(xml)
    else:
        (source / 'DT-INF').mkdir()
        metadata = source / 'src/Configuration'
        metadata.mkdir(parents=True)
        (metadata / 'Configuration.mdo').write_text('<Configuration/>')
    v8 = Mock()
    v8.create_infobase.return_value = 0
    v8.load_config_from_cf.return_value = 0
    v8.load_config_from_files.return_value = 0
    v8.update_database_configuration.return_value = 0
    edt = Mock()
    def export(edt_project, xml_output, workspace):
        xml_path = xml_output
        xml_path.mkdir(parents=True, exist_ok=True)
        (xml_path / 'Configuration.xml').write_text(xml)
        return 0
    edt.export_to_xml.side_effect = export
    prepare_base_infobase(base_ib=None, base_config=str(config), temp_dir=tmp_path,
                          v8_tool=v8, edt_tool=edt, logger=Logger(silent=True))
    v8.update_database_configuration.assert_called_once()
    if kind == 'cf':
        v8.load_config_from_cf.assert_called_once()
        v8.load_config_from_files.assert_not_called()
    else:
        v8.load_config_from_files.assert_called_once()
    assert edt.export_to_xml.call_count == (1 if kind == 'edt' else 0)


def test_existing_base_has_priority_over_invalid_configuration(tmp_path):
    v8, edt = Mock(), Mock()
    assert prepare_base_infobase(base_ib=str(tmp_path), base_config='missing', temp_dir=tmp_path,
                                 v8_tool=v8, edt_tool=edt, logger=Logger(silent=True)) == str(tmp_path)
    assert not v8.mock_calls and not edt.mock_calls



def test_invalid_base_configuration_rejected_before_creation(tmp_path):
    v8 = Mock()
    with pytest.raises(Exception):
        prepare_base_infobase(base_ib=None, base_config=str(tmp_path / 'missing'), temp_dir=tmp_path,
                              v8_tool=v8, logger=Logger(silent=True))
    v8.create_infobase.assert_not_called()


def test_edt_export_without_configuration_is_rejected(tmp_path):
    source = tmp_path / 'source'
    (source / 'DT-INF').mkdir(parents=True)
    metadata = source / 'src/Configuration'
    metadata.mkdir(parents=True)
    (metadata / 'Configuration.mdo').write_text('<Configuration/>')
    v8, edt = Mock(), Mock()
    edt.export_to_xml.return_value = 0
    with pytest.raises(Exception):
        prepare_base_infobase(base_ib=None, base_config=str(source), temp_dir=tmp_path,
                              v8_tool=v8, edt_tool=edt, logger=Logger(silent=True))
    v8.create_infobase.assert_not_called()
